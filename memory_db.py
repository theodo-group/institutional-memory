"""
Read-only relational projection of im-facts/1 markdown memory. The .md fact
blocks stay the single source of truth; load() parses them with memory_facts and
builds an in-memory SQLite DB (schema.sql). Facts rows map 1:1 to memory_facts.Fact.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import date
from pathlib import Path

SCHEMA_PATH = Path(__file__).with_name("schema.sql")
SCHEMA_SQL: str | None = None
TABLES = ("entities", "sources", "facts", "relationships")
TABLE_DIR = "/tables"
NULLS = {"", "none", "null", "open", "-", "n/a"}
AUTHORITY_RANK = {"policy": 4, "directory": 3, "handbook": 2, "user": 1, "inferred": 0}
DATE_COLS = {"effective_from", "valid_until", "observed_at", "effective_date", "valid_from"}


PROTOCOL_TEXT = """\
## Querying memory with SQL (read-only)

Memory is still the ```fact blocks in the .md files; edit those, never the database. To query or check them with SQL:
  python3 /mnt/session/uploads/tools/memq.py /mnt/memory --as-of YYYY-MM-DD "SELECT claim, source FROM facts_as_of WHERE subject='people.role.head-of-engineering'"
  python3 /mnt/session/uploads/tools/memq.py /mnt/memory --check --as-of YYYY-MM-DD     # parse errors, conflicting/expired active facts, dangling supersession
Tables: facts (same columns as the fact block keys, plus path, line), entities, sources, relationships.
Views: facts_as_of (true on --as-of), fact_history, current_org_chart, stale_facts. Use --as-of = today's date.
Query before answering, and run --check after writing facts; fix every error before finishing.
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


class Conn(sqlite3.Connection):
    parse_errors: list = []
    duplicate_ids: list = []


def connect(as_of: date | str | None = None, enforce: bool = True) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:", factory=Conn)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL or SCHEMA_PATH.read_text())
    if not enforce:
        conn.execute("DROP INDEX IF EXISTS uq_facts_active_subject")
    conn.execute("PRAGMA foreign_keys = OFF")
    if as_of is not None:
        set_as_of(conn, as_of)
    return conn


def set_as_of(conn: sqlite3.Connection, as_of: date | str) -> None:
    conn.execute("UPDATE ctx SET as_of = ?", (str(as_of),))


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
    fk_cols: dict[str, dict[int, str]] = {}
    for table, rowid, parent, fkid in conn.execute("PRAGMA foreign_key_check").fetchall():
        r = conn.execute(f"SELECT id FROM {table} WHERE rowid=?", (rowid,)).fetchone()
        if table not in fk_cols:
            fk_cols[table] = {fk["id"]: fk["from"] for fk in conn.execute(f"PRAGMA foreign_key_list({table})")}
        col = fk_cols[table].get(fkid)
        kind, severity = "fk_violation", "error"
        if table == "facts" and col == "superseded_by":
            kind = "dangling_supersession"
        elif table == "facts" and col == "conflict_with":
            kind, severity = "dangling_conflict_with", "warning"
        issues.append(Issue(kind, severity, r["id"] if r else None,
                            f"{table}.{r['id'] if r else rowid} {col or ''} references missing {parent}"))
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


KIND_BY_PREFIX = {"pol": "policy", "proc": "process", "svc": "service", "cust": "customer", "gap": "gap"}
CONFLICT_RE = re.compile(r"CONFLICT with ([^\s,;]+)")


def derive_entity(subject: str) -> tuple[str, str | None]:
    parts = subject.split(".")
    prefix = parts[0]
    if prefix == "people" and len(parts) >= 3 and parts[1] == "role":
        return f"role:{'.'.join(parts[2:])}", "holder"
    if prefix == "people" and len(parts) >= 3:
        return f"person:{parts[1]}", "-".join(parts[2:])
    kind = KIND_BY_PREFIX.get(prefix, prefix)
    if len(parts) >= 2:
        return f"{kind}:{parts[1]}", "-".join(parts[2:]) or None
    return f"{kind}:{prefix}", None


def _name(slug: str) -> str:
    return slug.replace("-", " ").replace(".", " ").title()


def derive(conn: sqlite3.Connection) -> None:
    """Fill sources, entities and relationships from the facts table. Idempotent."""
    conn.execute("DELETE FROM relationships")
    rows = conn.execute("SELECT * FROM facts").fetchall()
    sources: dict[str, tuple[str, str]] = {}
    for r in rows:
        if r["source"]:
            cur = sources.get(r["source"])
            ef = r["effective_from"] or ""
            if cur is None or (ef and ef < cur[1]):
                sources[r["source"]] = (r["authority"] or "inferred", ef or None)
    for sid, (auth, eff) in sources.items():
        conn.execute("INSERT OR REPLACE INTO sources (id, doc, authority, authority_rank, effective_date) VALUES (?,?,?,?,?)",
                     (sid, sid.split("#")[0], auth, AUTHORITY_RANK.get(auth, 0), eff))
    for r in rows:
        ent, pred = (r["entity"], r["predicate"]) if r["entity"] else derive_entity(r["subject"])
        conn.execute("UPDATE facts SET entity=?, predicate=COALESCE(predicate, ?) WHERE id=?", (ent, pred, r["id"]))
        for ref in (ent, r["object_ref"]):
            if ref:
                kind, _, slug = ref.partition(":")
                conn.execute("INSERT OR IGNORE INTO entities (id, kind, name) VALUES (?,?,?)", (ref, kind, _name(slug)))
        m = CONFLICT_RE.search(r["note"] or "")
        if m and not r["conflict_with"]:
            conn.execute("UPDATE facts SET conflict_with=? WHERE id=?", (m.group(1), r["id"]))
        if r["predicate"] == "holds-role" and r["entity"] and r["object_ref"] and r["effective_from"]:
            conn.execute(
                "INSERT INTO relationships (id, person_id, role_id, team_id, valid_from, valid_until, source, status, note) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                ("rel:" + r["id"], r["entity"], r["object_ref"], None, r["effective_from"], r["valid_until"],
                 r["source"], r["status"], r["note"]))
    conn.commit()


def _iso(d):
    return d.isoformat() if d else None


def load(files: dict[str, str], as_of: date | str | None = None) -> sqlite3.Connection:
    """Read-only projection of im-facts/1 markdown fact blocks. Parse errors land in conn.parse_errors."""
    import memory_facts

    facts, errors = memory_facts.parse_store(files)
    conn = connect(as_of or date.today(), enforce=False)
    # WARNING: the projection must load whatever parsed, even facts that break schema CHECKs
    # (empty validity window, self-supersession); validate()/integrity_report() report those.
    conn.execute("PRAGMA ignore_check_constraints = ON")
    seen: dict[str, int] = {}
    for f in facts:
        fid = f.id
        if fid in seen:
            seen[fid] += 1
            conn.duplicate_ids = [*conn.duplicate_ids, fid]
            fid = f"{fid}#dup{seen[fid]}"
        else:
            seen[fid] = 0
        conn.execute(
            "INSERT INTO facts (id, subject, claim, source, authority, effective_from, valid_until, observed_at, confidence,"
            " status, superseded_by, scope, note, entity, predicate, object_ref, path, line, conflict_with, origin, trust) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (fid, f.subject, f.claim, f.source, f.authority, _iso(f.effective_from), _iso(f.valid_until), _iso(f.observed_at),
             f.confidence, f.status, f.superseded_by, f.scope, f.note, f.entity, f.predicate, f.object_ref, f.path, f.line,
             ((f.conflict_with or "").split(",")[0].strip() or None), f.origin, f.trust),
        )
    derive(conn)
    conn.execute("PRAGMA ignore_check_constraints = OFF")
    conn.parse_errors = errors
    return conn


def to_md_store(conn: sqlite3.Connection) -> dict[str, str]:
    """Render facts rows as im-facts/1 markdown (one file per subject prefix), for tests and demos."""
    import memory_facts

    files: dict[str, list[str]] = {}
    for r in conn.execute("SELECT * FROM facts ORDER BY subject, effective_from"):
        d = lambda v: date.fromisoformat(v) if v else None
        fact = memory_facts.Fact(
            id=r["id"], subject=r["subject"], claim=r["claim"], source=r["source"], authority=r["authority"],
            effective_from=d(r["effective_from"]), valid_until=d(r["valid_until"]), observed_at=d(r["observed_at"]),
            confidence=r["confidence"], status=r["status"], superseded_by=r["superseded_by"], scope=r["scope"],
            path="", note=r["note"], entity=r["entity"], predicate=r["predicate"], object_ref=r["object_ref"], origin=r["origin"], trust=r["trust"],
        )
        files.setdefault(f"/{r['subject'].split('.')[0]}.md", []).append(memory_facts.render_fact(fact))
    return {p: f"# {p[1:-3]}\n\n" + "\n".join(blocks) for p, blocks in files.items()}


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
    files[f"{TABLE_DIR}/schema.sql"] = SCHEMA_SQL or SCHEMA_PATH.read_text()
    as_of = as_of or conn.execute("SELECT as_of FROM ctx").fetchone()[0]
    files["/INDEX.md"] = render_index(conn, as_of)
    return files
