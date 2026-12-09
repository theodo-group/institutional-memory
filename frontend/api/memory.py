"""Memory explorer API: facts, supersession chains, integrity, usage heat, org chart, raw files."""

from __future__ import annotations

import hashlib
import os
import sqlite3
import sys
import threading
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import memory_db  # noqa: E402
import memory_facts  # noqa: E402
from session_runner import BUDGETS, store_stats  # noqa: E402

FIXTURE_DIR = ROOT / "outputs" / "memory-db"
USAGE_DB = ROOT / ".memory_usage.sqlite"
_lock = threading.Lock()
_client = None
_content_cache: dict[str, tuple[str, str]] = {}


def _q(req, key: str, default: str | None = None) -> str | None:
    q = getattr(req, "query", None) or {}
    v = q.get(key, default)
    if isinstance(v, (list, tuple)):
        v = v[0] if v else default
    return v if v not in ("", None) else default


def _err(message: str, status: int = 400) -> dict:
    return {"error": message, "status": status}


def _client_():
    global _client
    with _lock:
        if _client is None:
            from dotenv import load_dotenv

            load_dotenv(ROOT / ".env")
            if not os.environ.get("ANTHROPIC_API_KEY"):
                raise RuntimeError("ANTHROPIC_API_KEY is not set (environment or .env).")
            from anthropic import Anthropic

            _client = Anthropic()
        return _client


def _fixture_files(name: str) -> dict[str, str]:
    base = (FIXTURE_DIR / name).resolve()
    if FIXTURE_DIR.resolve() not in base.parents:
        raise ValueError("bad fixture name")
    if not base.is_dir():
        from scripts import seed_memory_db

        seed_memory_db.sys.argv = ["seed", str(FIXTURE_DIR)]
        seed_memory_db.main()
    return {"/" + str(p.relative_to(base)): p.read_text() for p in sorted(base.rglob("*.md"))}


def _live_store(store_id: str) -> tuple[dict[str, str], dict[str, str], str]:
    c = _client_()
    files: dict[str, str] = {}
    ids: dict[str, str] = {}
    shas = []
    for item in c.beta.memory_stores.memories.list(store_id, path_prefix="/", view="basic"):
        if item.type != "memory":
            continue
        cached = _content_cache.get(item.id)
        if cached and cached[0] == item.content_sha256:
            content = cached[1]
        else:
            full = c.beta.memory_stores.memories.retrieve(item.id, memory_store_id=store_id, view="full")
            content = full.content or ""
            _content_cache[item.id] = (item.content_sha256, content)
        files[item.path] = content
        ids[item.path] = item.id
        shas.append(item.content_sha256)
    return dict(sorted(files.items())), ids, hashlib.sha256("".join(sorted(shas)).encode()).hexdigest()[:12]


def _store_ids() -> dict:
    import json

    p = ROOT / ".stores.json"
    if p.exists():
        d = json.loads(p.read_text())
        d.setdefault("tenants", {})
        d.setdefault("users", {})
        return d
    legacy = ROOT / ".memory_store_id"
    return {"org": legacy.read_text().strip() if legacy.exists() else None, "tenants": {}, "users": {}}


def _sources(source: str, tenant: str | None, user: str | None) -> list[dict]:
    """Return [{scope, name, id, files, ids, sha}] for every available store."""
    out = []
    if source.startswith("fixture:"):
        files = _fixture_files(source.split(":", 1)[1])
        sha = hashlib.sha256("".join(k + v for k, v in files.items()).encode()).hexdigest()[:12]
        out.append({"scope": "org", "name": source, "id": source, "files": files, "ids": {}, "sha": sha})
        return out
    ids = _store_ids()
    wanted = [("org", "org", ids.get("org"))]
    if tenant and ids["tenants"].get(tenant):
        wanted.append(("tenant", tenant, ids["tenants"][tenant]))
    if user and ids["users"].get(user):
        wanted.append(("user", user, ids["users"][user]))
    for scope, name, sid in wanted:
        if not sid:
            continue
        files, mids, sha = _live_store(sid)
        out.append({"scope": scope, "name": name, "id": sid, "files": files, "ids": mids, "sha": sha})
    return out


def _d(v):
    return v.isoformat() if v else None


def _usage(facts, now):
    if not USAGE_DB.exists():
        return {}, {"sessions": 0, "days": 0.0}
    from curator import usage

    conn = sqlite3.connect(f"file:{USAGE_DB}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        cfg = usage.load_config()
        scores = {f.id: usage.score_fact(f, conn, now, cfg) for f in facts}
        tags = {}
        for p in usage.usage_proposals(facts, conn, now=now, config=cfg):
            tags[p.fact_id] = p.op
        obs = usage.observation(conn, now)
        for fid, s in scores.items():
            s["tag"] = tags.get(fid)
        return scores, obs
    except sqlite3.Error:
        return {}, {"sessions": 0, "days": 0.0}
    finally:
        conn.close()


def _state(f, as_of: date) -> str:
    if f.status == "retracted":
        return "retracted"
    if f.effective_from and f.effective_from > as_of:
        return "future"
    if f.valid_until and as_of >= f.valid_until:
        return "superseded" if f.status == "superseded" else "expired"
    return "live"


def build_snapshot(sources: list[dict], scope: str, as_of: date, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    stores = []
    for s in sources:
        st = store_stats(s["files"], s["scope"])
        b = BUDGETS.get(s["scope"], {})
        stores.append({
            "scope": s["scope"], "name": s["name"], "id": s["id"], "sha": s["sha"],
            "files": st["files"], "chars": st["chars"], "largest": st["largest"],
            "over_budget": st.get("over_budget", False),
            "max_files": b.get("max_files"), "max_chars": b.get("max_chars"),
        })
    chosen = [s for s in sources if scope in ("all", s["scope"])] or sources[:1]
    files = {}
    for s in chosen:
        for p, t in s["files"].items():
            files[p if len(chosen) == 1 else f"{s['scope']}:{p}"] = t
    facts, parse_errors = memory_facts.parse_store(files)
    issues = memory_facts.validate(facts, as_of)
    usage, obs = _usage(facts, now)
    conn = memory_db.load(files, as_of)
    try:
        org = [dict(r) for r in conn.execute("SELECT * FROM current_org_chart")]
    finally:
        conn.close()
    by_id = {f.id: f for f in facts}
    chains = {}
    for subj in sorted({f.subject for f in facts}):
        h = memory_facts.history(facts, subj)
        if len(h) > 1:
            chains[subj] = [f.id for f in h]
    out_facts = []
    for f in facts:
        u = usage.get(f.id)
        out_facts.append({
            "id": f.id, "subject": f.subject, "claim": f.claim, "source": f.source, "authority": f.authority,
            "effective_from": _d(f.effective_from), "valid_until": _d(f.valid_until), "observed_at": _d(f.observed_at),
            "confidence": f.confidence, "status": f.status, "superseded_by": f.superseded_by,
            "scope": f.scope, "path": f.path, "line": f.line, "note": f.note, "entity": f.entity,
            "predicate": f.predicate, "object_ref": f.object_ref, "conflict_with": f.conflict_ids,
            "origin": f.origin, "trust": f.trust, "state": _state(f, as_of),
            "usage": u, "dangling_successor": bool(f.superseded_by and f.superseded_by not in by_id),
        })
    relations = [
        {"fact_id": f["id"], "entity": f["entity"], "predicate": f["predicate"], "object_ref": f["object_ref"],
         "claim": f["claim"]}
        for f in out_facts if f["state"] == "live" and f["entity"] and f["object_ref"]
    ]
    sev = {"error": 0, "warning": 0}
    for i in issues:
        sev[i.severity] = sev.get(i.severity, 0) + 1
    sev["error"] += len(parse_errors)
    return {
        "as_of": as_of.isoformat(), "scope": scope, "stores": stores, "facts": out_facts, "chains": chains,
        "issues": [{"kind": i.kind, "severity": i.severity, "fact_id": i.fact_id, "path": i.path, "message": i.message}
                   for i in issues]
        + [{"kind": "parse_error", "severity": "error", "fact_id": None, "path": e.path,
            "message": f"line {e.line}: {e.message}"} for e in parse_errors],
        "counts": sev, "org_chart": org, "relations": relations,
        "usage_observed": obs, "range": _range(out_facts),
    }


def _range(facts: list[dict]) -> dict:
    ds = [d for f in facts for d in (f["effective_from"], f["valid_until"]) if d]
    return {"min": min(ds) if ds else None, "max": max(ds) if ds else None}


def _as_of(req) -> date:
    v = _q(req, "as_of")
    return date.fromisoformat(v) if v else date.today()


def get_snapshot(req) -> dict:
    try:
        sources = _sources(_q(req, "source", "live"), _q(req, "tenant"), _q(req, "user"))
        return build_snapshot(sources, _q(req, "scope", "org"), _as_of(req))
    except (RuntimeError, ValueError) as exc:
        return _err(str(exc))


def get_fingerprint(req) -> dict:
    try:
        sources = _sources(_q(req, "source", "live"), _q(req, "tenant"), _q(req, "user"))
    except (RuntimeError, ValueError) as exc:
        return _err(str(exc))
    usage_m = USAGE_DB.stat().st_mtime_ns if USAGE_DB.exists() else 0
    return {"fingerprint": "|".join(s["sha"] for s in sources) + f"|{usage_m}"}


def get_raw(req) -> dict:
    try:
        sources = _sources(_q(req, "source", "live"), _q(req, "tenant"), _q(req, "user"))
    except (RuntimeError, ValueError) as exc:
        return _err(str(exc))
    scope = _q(req, "scope", "org")
    return {"files": [
        {"scope": s["scope"], "path": p, "memory_id": s["ids"].get(p), "content": t}
        for s in sources if scope in ("all", s["scope"]) for p, t in s["files"].items()
    ]}


def get_versions(req) -> dict:
    mid = _q(req, "memory_id")
    sid = _q(req, "store_id")
    if not mid or not sid:
        return _err("memory_id and store_id are required")
    if sid not in {v for v in (_store_ids().get("org"), *_store_ids()["tenants"].values(), *_store_ids()["users"].values())}:
        return _err("unknown store", 404)
    try:
        c = _client_()
    except RuntimeError as exc:
        return _err(str(exc))
    versions = []
    for v in c.beta.memory_stores.memory_versions.list(sid, memory_id=mid, view="full"):
        actor = v.created_by
        versions.append({"id": v.id, "operation": v.operation, "created_at": v.created_at.isoformat(),
                         "content": v.content, "actor": getattr(actor, "type", None),
                         "session_id": getattr(actor, "session_id", None)})
    versions.sort(key=lambda v: v["created_at"])
    return {"versions": versions}


ROUTES = {
    "GET /api/memory/snapshot": get_snapshot,
    "GET /api/memory/fingerprint": get_fingerprint,
    "GET /api/memory/raw": get_raw,
    "GET /api/memory/versions": get_versions,
}
