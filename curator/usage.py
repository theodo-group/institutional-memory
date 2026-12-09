from __future__ import annotations

import json
import math
import os
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "schema_usage.sql"
CONFIG = Path(__file__).with_name("usage_config.json")
DEFAULT_DB = ".memory_usage.sqlite"

try:
    from curator.staging import Proposal
except Exception:
    @dataclass
    class Proposal:
        op: str
        fact_id: str | None = None
        subject: str | None = None
        reason: str = ""
        evidence: dict[str, Any] = field(default_factory=dict)
        source: str = "usage"

_SLUG = re.compile(r"[a-z0-9][a-z0-9._-]*[a-z0-9]")
_MEM = "/mnt/memory"
_READ_TOOLS = {"read", "view", "cat", "open"}
_GREP_TOOLS = {"grep", "glob", "search"}


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    return json.loads(Path(path or CONFIG).read_text())


def db_path(path: str | Path | None = None) -> Path:
    return Path(path or os.environ.get("MEMORY_USAGE_DB") or ROOT / DEFAULT_DB)


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path(path)) if path != ":memory:" else ":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA.read_text())
    return conn


def _split_mem_path(p: str) -> tuple[str | None, str | None]:
    if _MEM not in p:
        return None, None
    rest = p.split(_MEM, 1)[1].lstrip("/")
    parts = rest.split("/", 1)
    if len(parts) == 2 and parts[1]:
        return parts[0], parts[1]
    return (parts[0] or None), None


def _facts_by_path(store_files: dict[str, str] | None) -> dict[str, list[tuple[str, str]]]:
    out: dict[str, list[tuple[str, str]]] = {}
    if not store_files:
        return out
    import memory_facts
    facts, _ = memory_facts.parse_store(store_files)
    for f in facts:
        out.setdefault(f.path, []).append((f.id, f.subject))
    return out


def _result_text(ev: dict[str, Any]) -> str:
    for k in ("output", "result", "content", "stdout"):
        v = ev.get(k)
        if v:
            return v if isinstance(v, str) else json.dumps(v, default=str)
    return ""


def extract_hits(tool_events: list[dict[str, Any]], store_files: dict[str, str] | None = None,
                 known_subjects: set[str] | None = None) -> list[dict[str, Any]]:
    by_path = _facts_by_path(store_files)
    subjects = set(known_subjects or ())
    for lst in by_path.values():
        subjects.update(s for _, s in lst)
    hits: list[dict[str, Any]] = []

    def add(kind, name, command, store, path, fact_id, subject):
        hits.append({"kind": kind, "tool": name, "command": command, "store": store,
                     "path": path, "fact_id": fact_id, "subject": subject})

    def for_path(kind, name, command, p):
        store, rel = _split_mem_path(p)
        if store is None:
            return
        cand = (by_path.get(rel) or by_path.get(f"{store}/{rel}") or by_path.get("/" + rel) or []) if rel else []
        if cand:
            for fid, subj in cand:
                add(kind, name, command, store, rel, fid, subj)
        else:
            add(kind, name, command, store, rel, None, None)

    for ev in tool_events:
        name = str(ev.get("name", "")).lower()
        inp = ev.get("input") or {}
        p = str(inp.get("path") or inp.get("file_path") or "")
        cmd = str(inp.get("command") or inp.get("pattern") or inp.get("query") or p)
        if name == "bash":
            command = str(inp.get("command") or "")
            if "memq" in command:
                text = command + "\n" + _result_text(ev)
                toks = set(_SLUG.findall(text)) & subjects
                for s in sorted(toks):
                    add("query", name, command, None, None, None, s)
                if not toks:
                    add("query", name, command, None, None, None, None)
            elif _MEM in command:
                for m in re.findall(r"/mnt/memory[^\s'\"|;<>]*", command):
                    kind = "grep" if re.search(r"\b(grep|rg|find)\b", command) else "read"
                    for_path(kind, name, command, m)
        elif name in _READ_TOOLS and _MEM in p:
            for_path("read", name, cmd, p)
        elif name in _GREP_TOOLS and _MEM in (p + str(inp.get("pattern", ""))):
            if p:
                for_path("grep", name, cmd, p)
            res = _result_text(ev)
            for m in re.findall(r"/mnt/memory[^\s:'\"]*", res):
                for_path("grep", name, cmd, m)
    seen, uniq = set(), []
    for h in hits:
        k = (h["kind"], h["command"], h["store"], h["path"], h["fact_id"], h["subject"])
        if k not in seen:
            seen.add(k)
            uniq.append(h)
    return uniq


def log_hits(result: Any, *, question: str | None = None, tenant: str | None = None,
             user: str | None = None, store_files: dict[str, str] | None = None,
             known_subjects: set[str] | None = None, db: str | Path | None = None,
             now: datetime | None = None) -> int:
    try:
        ts = (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")
        hits = extract_hits(result.tool_events, store_files, known_subjects)
        conn = connect(db)
        try:
            conn.execute("INSERT OR REPLACE INTO usage_sessions VALUES (?,?,?,?,?)",
                         (result.session_id, ts, tenant, user, question))
            conn.executemany(
                "INSERT INTO memory_hits (ts,session_id,tenant,user,store,path,fact_id,subject,kind,tool,command,question)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                [(ts, result.session_id, tenant, user, h["store"], h["path"], h["fact_id"], h["subject"],
                  h["kind"], h["tool"], h["command"], question) for h in hits])
            conn.commit()
        finally:
            conn.close()
        return len(hits)
    except Exception:
        return 0


def _parse_ts(s: str) -> datetime:
    d = datetime.fromisoformat(s)
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _stats(conn: sqlite3.Connection, fact_id: str, subject: str) -> dict[str, Any]:
    rows = conn.execute(
        "SELECT ts, session_id, COALESCE(question, command) q FROM memory_hits "
        "WHERE fact_id = ? OR (fact_id IS NULL AND subject = ?)", (fact_id, subject)).fetchall()
    return {"hits": len(rows), "queries": len({r["q"] for r in rows}),
            "sessions": len({r["session_id"] for r in rows}),
            "last": max((_parse_ts(r["ts"]) for r in rows), default=None)}


def score_fact(fact: Any, conn: sqlite3.Connection, now: datetime, cfg: dict[str, Any]) -> dict[str, Any]:
    st = _stats(conn, fact.id, fact.subject)
    w = cfg["weights"]
    h = min(1.0, math.log1p(st["hits"]) / math.log1p(cfg["hit_cap"]))
    q = min(1.0, st["queries"] / cfg["query_cap"])
    if st["last"] is None:
        r = 0.0
    else:
        age = max(0.0, (now - st["last"]).total_seconds() / 86400)
        r = 0.5 ** (age / cfg["half_life_days"])
    a = cfg["authority_rank"].get(fact.authority or "", 0) / 4
    a *= cfg["confidence_factor"].get(getattr(fact, "confidence", None) or "medium", 0.85)
    score = w["hits"] * h + w["queries"] * q + w["recency"] * r + w["authority"] * a
    return {"score": round(score, 4), **{k: st[k] for k in ("hits", "queries", "sessions")}}


def observation(conn: sqlite3.Connection, now: datetime) -> dict[str, Any]:
    row = conn.execute("SELECT COUNT(*) n, MIN(ts) first FROM usage_sessions").fetchone()
    days = (now - _parse_ts(row["first"])).total_seconds() / 86400 if row["first"] else 0.0
    return {"sessions": row["n"], "days": days}


def _is_current(f: Any, today: date) -> bool:
    return (f.status != "retracted" and (f.effective_from is None or f.effective_from <= today)
            and (f.valid_until is None or today < f.valid_until))


def usage_proposals(facts: list[Any], conn: sqlite3.Connection, *, now: datetime | None = None,
                    config: dict[str, Any] | None = None) -> list[Proposal]:
    cfg = config or load_config()
    now = now or datetime.now(timezone.utc)
    obs = observation(conn, now)
    if obs["sessions"] < cfg["min_sessions_observed"] or obs["days"] < cfg["min_observation_days"]:
        return []
    today = now.date()
    current_by_subject: dict[tuple[str, str], list[Any]] = {}
    for f in facts:
        if f.status == "active" and _is_current(f, today):
            current_by_subject.setdefault((f.scope, f.subject), []).append(f)
    out: list[Proposal] = []
    for f in facts:
        if f.status == "retracted":
            continue
        s = score_fact(f, conn, now, cfg)
        ev = {**s, "observed_sessions": obs["sessions"], "observed_days": round(obs["days"], 1)}
        if (f.status == "active" and s["score"] >= cfg["promote_score_min"]
                and s["hits"] >= cfg["promote_min_hits"] and s["queries"] >= cfg["promote_min_queries"]):
            out.append(Proposal(op="promote", fact_id=f.id, subject=f.subject,
                                reason="frequently used across distinct queries", evidence=ev))
            continue
        if s["score"] > cfg["prune_score_max"]:
            continue
        if f.authority == "policy":
            continue
        peers = current_by_subject.get((f.scope, f.subject), [])
        if f.status == "active" and _is_current(f, today) and len(peers) <= 1:
            continue
        if f.status == "active" and f.conflict_with:
            continue
        out.append(Proposal(op="prune", fact_id=f.id, subject=f.subject,
                            reason="low usage score; status transition only", evidence=ev))
    return out
