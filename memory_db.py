"""
Relational memory: text tables (JSONL) stored in a memory store, loaded into
in-memory SQLite using schema.sql. Facts rows map 1:1 to memory_facts.Fact.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import date
from pathlib import Path

SCHEMA_PATH = Path(__file__).with_name("schema.sql")
TABLES = ("entities", "sources", "facts", "relationships")
TABLE_DIR = "/tables"
NULLS = {"", "none", "null", "open", "-", "n/a"}
AUTHORITY_RANK = {"policy": 4, "directory": 3, "handbook": 2, "user": 1, "inferred": 0}
DATE_COLS = {"effective_from", "valid_until", "observed_at", "effective_date", "valid_from"}

FACT_COLUMNS = (
    "id", "subject", "claim", "source", "authority", "effective_from", "valid_until",
    "observed_at", "confidence", "status", "superseded_by", "scope", "note",
    "entity_id", "predicate", "object_value", "object_id", "conflict_with",
)

PROTOCOL_TEXT = """\
## Relational memory protocol

Memory is a set of JSONL tables under /tables/ in each mounted store (one JSON object per line):
entities.jsonl, sources.jsonl, facts.jsonl, relationships.jsonl, plus schema.sql and INDEX.md.
Never hand-edit the JSONL for updates; use sqlite3 so constraints apply.

LOAD (python3 in the container, M = /mnt/memory/<store>):
  import sqlite3, json, os
  db = sqlite3.connect(":memory:"); db.executescript(open(M + "/tables/schema.sql").read())
  db.execute("PRAGMA foreign_keys=OFF")
  for t in ("entities", "sources", "facts", "relationships"):
      p = f"{M}/tables/{t}.jsonl"
      for line in (open(p) if os.path.exists(p) else []):
          if line.strip():
              r = json.loads(line)
              db.execute(f"INSERT INTO {t} ({','.join(r)}) VALUES ({','.join('?'*len(r))})", list(r.values()))
  db.execute("UPDATE ctx SET as_of=?", (TODAY,))   # TODAY = 'Today's date' from the first user message

QUERY:
  current value:  SELECT claim, source, effective_from FROM current_facts WHERE subject=? AND scope=?;
  as of a date:   UPDATE ctx SET as_of='2026-01-15'; then query current_facts again.
  history:        SELECT * FROM fact_history WHERE subject=?;
  org chart:      SELECT * FROM current_org_chart;
  stale:          SELECT id, subject, valid_until FROM stale_facts;
Answer from current_facts, and mention history when a value changed.

INSERT a new fact: id = '<subject>@<effective_from>'; fill source (a sources.id), authority, effective_from,
observed_at (= today), status='active', scope ('org' unless told otherwise), confidence.
Keep valid_until NULL while open. Dates are ISO YYYY-MM-DD; valid_until is exclusive.

SUPERSEDE (never delete): in one transaction
  1. INSERT the new fact row (status 'active').
  2. UPDATE facts SET status='superseded', valid_until=<new effective_from>, superseded_by=<new id> WHERE id=<old id>.
Only supersede when the new source has the same or higher authority rank (policy 4 > directory 3 > handbook 2 >
user 1 > inferred 0) and a later effective_from. Otherwise keep the old fact active and put the disagreement in note.
If a newer document is silent on an old rule, supersede it with a fact whose claim starts 'UNCLEAR:' and confidence 'low'.
Same-authority conflict with no date ordering: keep both active, set conflict_with on each to the other's id.
Retract a wrong fact: UPDATE facts SET status='retracted', note=<reason>.
People moves: close the old relationships row (valid_until) and insert a new one; add entities/sources rows first (FK order).

SAVE (always before finishing): run the PRAGMA foreign_key_check and
  SELECT scope, subject, COUNT(*) FROM facts WHERE status='active' AND conflict_with IS NULL GROUP BY 1,2 HAVING COUNT(*)>1;
fix any result, then rewrite each /tables/<t>.jsonl from `SELECT * FROM <t> ORDER BY id` (json.dumps of dict rows,
NULLs as null, one per line) and refresh INDEX.md (row counts, then a table of current facts: subject | claim | source).
"""


@dataclass
class Issue:
    kind: str
    severity: str
    fact_id: str | None
    message: str


def _norm(col: str, value):
    if isinstance(value, str) and value.strip().lower() in NULLS and col != "claim":
        return None
    return value


def connect(as_of: date | str | None = None, enforce: bool = True) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_PATH.read_text())
    if not enforce:
        conn.execute("DROP INDEX IF EXISTS uq_facts_active_subject")
    conn.execute("PRAGMA foreign_keys = OFF")
    if as_of is not None:
        set_as_of(conn, as_of)
    return conn


def set_as_of(conn: sqlite3.Connection, as_of: date | str) -> None:
    conn.execute("UPDATE ctx SET as_of = ?", (str(as_of),))


def parse_jsonl(text: str) -> list[dict]:
    rows = []
    for n, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as e:
            raise ValueError(f"line {n}: {e}") from e
    return rows


def load_store(files: dict[str, str], as_of: date | str | None = None, enforce: bool = False) -> sqlite3.Connection:
    conn = connect(as_of or date.today(), enforce=enforce)
    for table in TABLES:
        text = files.get(f"{TABLE_DIR}/{table}.jsonl")
        if not text:
            continue
        for row in parse_jsonl(text):
            row = {k: _norm(k, v) for k, v in row.items()}
            cols = ",".join(row)
            conn.execute(f"INSERT INTO {table} ({cols}) VALUES ({','.join('?' * len(row))})", list(row.values()))
    conn.commit()
    return conn


def insert_rows(conn: sqlite3.Connection, table: str, rows: list[dict]) -> None:
    for row in rows:
        row = {k: _norm(k, v) for k, v in row.items()}
        conn.execute(f"INSERT INTO {table} ({','.join(row)}) VALUES ({','.join('?' * len(row))})", list(row.values()))
    conn.commit()


def supersede(conn: sqlite3.Connection, old_id: str, new: dict) -> None:
    conn.execute(
        "UPDATE facts SET status='superseded', valid_until=?, superseded_by=? WHERE id=?",
        (new["effective_from"], new["id"], old_id),
    )
    insert_rows(conn, "facts", [{**new, "status": "active"}])
    conn.commit()


def current_value(conn: sqlite3.Connection, subject: str, as_of: date | str, scope: str = "org") -> sqlite3.Row | None:
    rows = conn.execute(
        "SELECT * FROM facts WHERE subject=? AND scope=? AND status <> 'retracted' "
        "AND (effective_from IS NULL OR effective_from <= ?) AND (valid_until IS NULL OR ? < valid_until)",
        (subject, scope, str(as_of), str(as_of)),
    ).fetchall()
    rows.sort(key=lambda r: (r["status"] == "active", AUTHORITY_RANK.get(r["authority"] or "", -1), r["effective_from"] or ""), reverse=True)
    return rows[0] if rows else None


def history(conn: sqlite3.Connection, subject: str, scope: str | None = None) -> list[sqlite3.Row]:
    sql = "SELECT * FROM fact_history WHERE subject=?"
    args: list = [subject]
    if scope:
        sql += " AND scope=?"
        args.append(scope)
    return conn.execute(sql, args).fetchall()


def stale_facts(conn: sqlite3.Connection, as_of: date | str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM facts WHERE status='active' AND valid_until IS NOT NULL AND valid_until <= ?", (str(as_of),)
    ).fetchall()


def conflicting_active(conn: sqlite3.Connection) -> list[tuple[sqlite3.Row, sqlite3.Row]]:
    rows = conn.execute("SELECT * FROM facts WHERE status='active' ORDER BY scope, subject, effective_from").fetchall()
    out = []
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            if (a["scope"], a["subject"]) != (b["scope"], b["subject"]):
                break
            a_end, b_end = a["valid_until"] or "9999-12-31", b["valid_until"] or "9999-12-31"
            if (a["effective_from"] or "") < b_end and (b["effective_from"] or "") < a_end:
                out.append((a, b))
    return out


def integrity_report(conn: sqlite3.Connection, as_of: date | str) -> list[Issue]:
    issues: list[Issue] = []
    for table, rowid, parent, _ in conn.execute("PRAGMA foreign_key_check").fetchall():
        r = conn.execute(f"SELECT id FROM {table} WHERE rowid=?", (rowid,)).fetchone()
        kind = "dangling_supersession" if table == "facts" and parent == "facts" else "fk_violation"
        issues.append(Issue(kind, "error", r["id"] if r else None, f"{table}.{r['id'] if r else rowid} references missing {parent}"))
    for r in conn.execute("SELECT id FROM facts WHERE status='superseded' AND superseded_by IS NULL"):
        issues.append(Issue("missing_superseded_by", "error", r["id"], "superseded fact has no successor"))
    for r in conn.execute("SELECT id FROM facts WHERE status='active' AND superseded_by IS NOT NULL"):
        issues.append(Issue("inconsistent_status", "error", r["id"], "active fact names a successor"))
    for r in conn.execute("SELECT id FROM facts WHERE id=superseded_by"):
        issues.append(Issue("self_supersession", "error", r["id"], "fact supersedes itself"))
    for a, b in conflicting_active(conn):
        flagged = a["conflict_with"] == b["id"] or b["conflict_with"] == a["id"]
        issues.append(Issue("flagged_conflict" if flagged else "conflicting_active", "warning" if flagged else "error",
                            a["id"], f"{a['id']} and {b['id']} are both active for {a['subject']} with overlapping windows"))
    for r in stale_facts(conn, as_of):
        issues.append(Issue("expired_active", "error", r["id"], f"active but valid_until {r['valid_until']} <= {as_of}"))
    for r in conn.execute(
        "SELECT o.id AS oid, o.authority AS oa, n.id AS nid, n.authority AS na FROM facts o JOIN facts n ON n.id=o.superseded_by"
    ):
        if AUTHORITY_RANK.get(r["na"] or "", -1) < AUTHORITY_RANK.get(r["oa"] or "", -1):
            issues.append(Issue("authority_inversion", "error", r["oid"], f"{r['oid']} ({r['oa']}) superseded by lower authority {r['nid']} ({r['na']})"))
    return issues


def facts_from_store(files: dict[str, str]):
    import memory_facts

    conn = load_store(files)
    out = []
    for r in conn.execute("SELECT * FROM facts ORDER BY id"):
        d = lambda v: date.fromisoformat(v) if v else None
        out.append(memory_facts.Fact(
            id=r["id"], subject=r["subject"], claim=r["claim"], source=r["source"], authority=r["authority"],
            effective_from=d(r["effective_from"]), valid_until=d(r["valid_until"]), observed_at=d(r["observed_at"]),
            confidence=r["confidence"], status=r["status"], superseded_by=r["superseded_by"], scope=r["scope"],
            path=f"{TABLE_DIR}/facts.jsonl", note=r["note"],
        ))
    return out


def render_index(conn: sqlite3.Connection, as_of: date | str) -> str:
    set_as_of(conn, as_of)
    lines = ["# Memory index", "", "schema: im-relational/1", f"as_of: {as_of}", "", "| table | rows |", "| --- | --- |"]
    for t in TABLES:
        lines.append(f"| {t} | {conn.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]} |")
    lines += ["", "## Current facts", "", "| subject | claim | source | since |", "| --- | --- | --- | --- |"]
    for r in conn.execute("SELECT subject, claim, source, effective_from FROM current_facts ORDER BY scope, subject"):
        lines.append(f"| {r['subject']} | {r['claim'].replace('|', '/')} | {r['source'] or ''} | {r['effective_from'] or ''} |")
    stale = stale_facts(conn, as_of)
    if stale:
        lines += ["", "## Stale (active but expired)", ""] + [f"- {r['id']} (valid_until {r['valid_until']})" for r in stale]
    superseded = conn.execute("SELECT COUNT(*) FROM facts WHERE status='superseded'").fetchone()[0]
    lines += ["", f"{superseded} superseded facts are kept in facts.jsonl; query fact_history.", ""]
    return "\n".join(lines)


def export_jsonl(conn: sqlite3.Connection, as_of: date | str | None = None) -> dict[str, str]:
    files: dict[str, str] = {}
    for t in TABLES:
        rows = conn.execute(f"SELECT * FROM {t} ORDER BY id").fetchall()
        files[f"{TABLE_DIR}/{t}.jsonl"] = "".join(json.dumps(dict(r), ensure_ascii=False) + "\n" for r in rows)
    files[f"{TABLE_DIR}/schema.sql"] = SCHEMA_PATH.read_text()
    as_of = as_of or conn.execute("SELECT as_of FROM ctx").fetchone()[0]
    files["/INDEX.md"] = render_index(conn, as_of)
    return files
