from __future__ import annotations

import json
import os
import queue
import sys
import threading
import time
from datetime import date
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import session_runner as sr  # noqa: E402
from frontend.apikit import ApiError, client  # noqa: E402

DEFAULT_QUESTION = "What is our current access policy for production systems, and who owns it?"
_HISTORY: list[dict[str, Any]] = []
_LOCK = threading.Lock()


def state_dir() -> Path:
    return Path(os.environ.get("IM_CHAT_STATE_DIR") or ROOT)


def _read(name: str) -> str | None:
    path = state_dir() / name
    return path.read_text().strip() if path.exists() else None


def _stores() -> dict[str, Any] | None:
    path = state_dir() / ".stores.json"
    if not path.exists():
        return None
    return sr.load_stores(path)


def doc_sets() -> dict[str, list[str]]:
    base = ROOT / "synthetic-data"
    out: dict[str, list[str]] = {}
    if base.exists():
        for d in sorted(p for p in base.iterdir() if p.is_dir()):
            names = sorted(f.name for f in d.glob("*.md"))
            if names:
                out[d.name] = names
    return out


def _doc_paths(selected: list[str]) -> list[Path]:
    known = doc_sets()
    paths: list[Path] = []
    for name in selected:
        if name in known:
            paths += sorted((ROOT / "synthetic-data" / name).glob("*.md"))
    return paths


def get_state(req: Any) -> dict[str, Any]:
    stores = _stores()
    agent, env = _read(".agent_id"), _read(".environment_id")
    return {
        "api_key": bool(os.environ.get("ANTHROPIC_API_KEY")),
        "ready": bool(stores and agent and env),
        "agent_id": agent,
        "environment_id": env,
        "tenants": sorted((stores or {}).get("tenants", {})),
        "users": sorted((stores or {}).get("users", {})),
        "doc_sets": doc_sets(),
        "budgets": sr.BUDGETS,
        "memq": sr.MEMQ_PATH.exists(),
        "default_question": DEFAULT_QUESTION,
        "default_max_cost_cents": sr.DEFAULT_MAX_COST_CENTS,
        "memory_modes": list(MEMORY_MODES),
        "default_memory_mode": DEFAULT_MEMORY_MODE,
    }


def get_stats(req: Any) -> dict[str, Any]:
    stores = _stores()
    if not stores:
        return {"stats": {}}
    q = getattr(req, "query", {}) or {}
    tenant, user = _one(q.get("tenant")), _one(q.get("user"))
    wanted = [("org", stores["org"])]
    if tenant in stores["tenants"]:
        wanted.append(("tenant", stores["tenants"][tenant]))
    if user in stores["users"]:
        wanted.append(("user", stores["users"][user]))
    c = client()
    stats = {scope: sr.store_stats(sr.fetch_store(c, sid), scope) for scope, sid in wanted}
    return {"stats": stats}


def _one(v: Any) -> str | None:
    if isinstance(v, list):
        v = v[0] if v else None
    return v or None


def get_history(req: Any) -> dict[str, Any]:
    return {"history": list(reversed(_HISTORY))}


def post_provision(req: Any) -> dict[str, Any]:
    body = req.body or {}
    if _stores() and _read(".agent_id"):
        raise ApiError("Already provisioned.", 409)
    prefix = str(body.get("prefix") or "im").strip() or "im"
    tenants = [t for t in body.get("tenants", []) if t]
    users = [u for u in body.get("users", []) if u]
    result = sr.provision(client(), prefix=prefix, tenant_ids=tenants, user_ids=users)
    d = state_dir()
    (d / ".agent_id").write_text(result["agent_id"])
    (d / ".environment_id").write_text(result["environment_id"])
    (d / ".stores.json").write_text(json.dumps(result["stores"], indent=2) + "\n")
    (d / ".memory_store_id").write_text(result["stores"]["org"])
    return get_state(req)


MEMORY_MODES = sr.MEMORY_MODES
DEFAULT_MEMORY_MODE = "deferred"
JOBS_FILE = ".memory_jobs.json"
REMOTE_WAIT_S = 600
_JOBS: dict[str, dict[str, Any]] = {}
_BUSY: dict[str, str] = {}
_COND = threading.Condition()
_FILE_LOCK = threading.Lock()


def _hold_reload(delta: int) -> None:
    # WARNING: reaches into the running server's Watcher so a .py hot reload waits for background memory turns.
    for name in ("__main__", "frontend.server", "server"):
        watcher = getattr(sys.modules.get(name), "WATCHER", None)
        if watcher is not None:
            (watcher.stream_opened if delta > 0 else watcher.stream_closed)()
            return


def _persisted() -> dict[str, list[str]]:
    try:
        return json.loads((state_dir() / JOBS_FILE).read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _persist(session_id: str, store_ids: list[str] | None) -> None:
    with _FILE_LOCK:
        data = _persisted()
        if store_ids is None:
            if session_id not in data:
                return
            data.pop(session_id, None)
        else:
            data[session_id] = store_ids
        path = state_dir() / JOBS_FILE
        if data:
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=2) + "\n")
            tmp.replace(path)
        elif path.exists():
            path.unlink()


def _remote_busy(mounted: set[str]) -> list[str]:
    """Memory turns started by an earlier server process (hot reload): still running on the API side?"""
    busy = []
    for sid, ids in _persisted().items():
        if any(j["session_id"] == sid for j in _JOBS.values()) or not (set(ids) & mounted):
            continue
        try:
            status = getattr(client().beta.sessions.retrieve(sid), "status", None)
        except Exception:
            status = None
        if status == "running":
            busy.append(sid)
        else:
            _persist(sid, None)
    return busy


def _blockers(mounted: set[str]) -> list[str]:
    return sorted({_JOBS[j]["session_id"] or j for sid, j in _BUSY.items() if sid in mounted and j in _JOBS})


def _job_view(job: dict[str, Any]) -> dict[str, Any]:
    keys = ("id", "session_id", "question", "tenant", "user", "memory_mode", "status", "writes", "write_log",
            "answer_elapsed", "memory_elapsed", "summary", "error", "started", "store_stats", "steps", "changes")
    return {k: job.get(k) for k in keys}


def _job_event(job: dict[str, Any], ev: dict[str, Any]) -> None:
    with _COND:
        job["events"].append(ev)
        _COND.notify_all()


def post_chat(req: Any) -> Iterator[dict[str, Any]]:
    body = req.body or {}
    question = str(body.get("question") or "").strip()
    stores, agent, env = _stores(), _read(".agent_id"), _read(".environment_id")
    if not (stores and agent and env):
        yield {"type": "error", "message": "Not provisioned yet."}
        return
    if not question:
        yield {"type": "error", "message": "Empty question."}
        return
    tenant, user = body.get("tenant") or None, body.get("user") or None
    today = body.get("today") or None
    cents = body.get("max_cost_cents")
    cents = sr.DEFAULT_MAX_COST_CENTS if cents is None else int(cents)
    selected = list(body.get("doc_sets") or [])
    mode = body.get("memory_mode") or DEFAULT_MEMORY_MODE
    if mode not in MEMORY_MODES:
        yield {"type": "error", "message": f"memory_mode must be one of {list(MEMORY_MODES)}"}
        return
    doc_paths = _doc_paths(selected)
    mounted = {stores["org"]}
    writable = {stores["org"]} if doc_paths else set()
    for kind, ident in (("tenants", tenant), ("users", user)):
        sid = stores.get(kind, {}).get(ident) if ident else None
        if sid:
            mounted.add(sid)
            writable.add(sid)

    job: dict[str, Any] = {
        "id": f"job{int(time.time() * 1000)}", "session_id": None, "question": question, "tenant": tenant,
        "user": user, "memory_mode": mode, "status": "queued", "writes": 0, "write_log": [], "events": [],
        "answer_elapsed": None, "memory_elapsed": None, "steps": 0, "changes": None, "summary": None, "error": None, "started": time.time(),
        "store_stats": {}, "finished": False,
    }
    announced = False
    deadline = time.time() + REMOTE_WAIT_S
    while True:
        remote = _remote_busy(mounted) if time.time() < deadline else []
        with _COND:
            local = _blockers(mounted)
            if not local and not remote:
                for sid in writable:
                    _BUSY[sid] = job["id"]
                _JOBS[job["id"]] = job
                break
        if not announced:
            announced = True
            yield {"type": "queued", "waiting_for": local + remote,
                   "message": "waiting for the previous answer's memory phase to finish"}
        with _COND:
            if _blockers(mounted) or remote:
                _COND.wait(1.0 if local else 3.0)

    q: queue.Queue[dict[str, Any] | None] = queue.Queue()
    closed = threading.Event()
    record: dict[str, Any] = {
        "ts": time.time(), "question": question, "tenant": tenant, "user": user, "today": today,
        "doc_sets": selected, "session_id": None, "stop_reason": "running", "cost": None,
        "memory_mode": mode, "memory_status": "pending" if mode == "deferred" else "inline", "memory_writes": None,
    }
    _HISTORY.append(record)

    def to_answer(ev: dict[str, Any] | None) -> None:
        if not closed.is_set():
            q.put(ev)
            if ev is None or ev.get("type") == "answer_done":
                closed.set()
                if ev is not None:
                    q.put(None)

    def on_event(ev: dict[str, Any]) -> None:
        t = ev["type"]
        if t == "session":
            record["session_id"] = job["session_id"] = ev["session_id"]
            job["status"] = "answering"
        elif t == "answer_done":
            job["answer_elapsed"] = ev.get("answer_elapsed")
            record["stop_reason"] = ev["stop_reason"]
            job["status"] = "memory" if ev.get("memory_pending") else "skipped"
            if ev.get("memory_pending"):
                _persist(job["session_id"], sorted(writable))
        elif t == "memory_phase":
            status = ev.get("status")
            if status == "progress":
                job["writes"] = ev.get("writes", job["writes"])
                job["steps"] = ev.get("steps", job.get("steps"))
            elif status in ("done", "error", "skipped"):
                job["status"] = status
                job["writes"] = ev.get("writes", job["writes"])
                job["memory_elapsed"] = ev.get("elapsed")
                job["summary"] = ev.get("summary")
                job["error"] = ev.get("error") or ev.get("reason")
                job["store_stats"] = ev.get("store_stats") or {}
                job["changes"] = ev.get("changes")
                record["memory_status"] = status
        elif t == "tool_use" and ev.get("phase") == "memory" and ev.get("memory_write"):
            job["write_log"].append({"name": ev.get("name"), "path": str(ev.get("memory_write"))[:300]})
        elif t == "final":
            record["stop_reason"] = record["stop_reason"] if mode == "deferred" else ev["stop_reason"]
            record["memory_writes"] = ev.get("memory_writes")
            cost = ((ev.get("usage") or {}).get("list_cost") or {}).get("amount")
            record["cost"] = float(cost) / 100 if cost is not None else None
        if mode == "deferred" and closed.is_set():
            _job_event(job, ev)
        else:
            to_answer(ev)

    def work() -> None:
        _hold_reload(+1)
        try:
            sr.run_session(
                client(), agent_id=agent, environment_id=env, stores=stores, question=question,
                title=f"ui-chat {tenant or '-'}/{user or '-'}", doc_paths=doc_paths,
                today=today if today else date.today(), tenant_id=tenant, user_id=user,
                budget=sr.budget_param(cents), mount_memq=bool(body.get("memq", True)),
                verbose=False, on_event=on_event, stream_deltas=True,
                prefetch_memory=bool(body.get("prefetch", False)), memory_mode=mode,
            )
        except Exception as exc:
            msg = f"{type(exc).__name__}: {exc}"
            if closed.is_set():
                job["error"] = msg
                _job_event(job, {"type": "memory_phase", "status": "error", "session_id": job["session_id"],
                                 "error": msg, "writes": job["writes"]})
            else:
                record["stop_reason"] = "error"
                to_answer({"type": "error", "message": msg})
            job["status"] = "error"
            record["memory_status"] = "error" if mode == "deferred" else record["memory_status"]
        finally:
            to_answer(None)
            with _COND:
                for sid in [s for s, j in _BUSY.items() if j == job["id"]]:
                    del _BUSY[sid]
                if job["status"] in ("queued", "answering", "memory"):
                    job["status"] = "done" if mode == "inline" else "error"
                job["finished"] = True
                _COND.notify_all()
            if job["session_id"]:
                _persist(job["session_id"], None)
            _hold_reload(-1)
            _prune()

    threading.Thread(target=work, daemon=True, name=f"chat-{job['id']}").start()
    while True:
        ev = q.get()
        if ev is None:
            return
        if ev.get("type") == "answer_done":
            ev = {**ev, "job": job["id"]}
        yield ev


def _prune(keep: int = 30) -> None:
    with _COND:
        finished = sorted((j for j in _JOBS.values() if j["finished"]), key=lambda j: j["started"])
        for j in finished[:-keep]:
            _JOBS.pop(j["id"], None)


def _find_job(key: str | None) -> dict[str, Any] | None:
    if not key:
        return None
    with _COND:
        return _JOBS.get(key) or next((j for j in _JOBS.values() if j["session_id"] == key), None)


def get_memory_events(req: Any) -> Iterator[dict[str, Any]]:
    """NDJSON: replay then follow one chat's background memory phase (?session=<session id or job id>)."""
    q = getattr(req, "query", {}) or {}
    job = _find_job(_one(q.get("session")) or _one(q.get("job")))
    if job is None:
        yield {"type": "memory_phase", "status": "unknown", "session_id": _one(q.get("session"))}
        return
    sent = 0
    while True:
        with _COND:
            while sent >= len(job["events"]) and not job["finished"]:
                _COND.wait(5.0)
            batch = job["events"][sent:]
            sent += len(batch)
            finished = job["finished"]
        yield from batch
        if finished and sent >= len(job["events"]):
            yield {"type": "memory_job", **_job_view(job)}
            return


def get_memory_status(req: Any) -> dict[str, Any]:
    with _COND:
        jobs = sorted(_JOBS.values(), key=lambda j: j["started"], reverse=True)
        active = [j for j in jobs if not j["finished"]]
        return {"busy": bool(active), "active": [_job_view(j) for j in active],
                "jobs": [_job_view(j) for j in jobs[:20]], "default_mode": DEFAULT_MEMORY_MODE}


ROUTES = {
    "GET /api/chat/state": get_state,
    "GET /api/chat/stats": get_stats,
    "GET /api/chat/history": get_history,
    "POST /api/chat/provision": post_provision,
    "POST /api/chat2": post_chat,
    "GET /api/chat/memory-events": get_memory_events,
    "GET /api/chat/memory-status": get_memory_status,
}
