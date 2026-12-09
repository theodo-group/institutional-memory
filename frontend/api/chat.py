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

DEFAULT_QUESTION = "What is our current access policy for production systems, and who owns it?"
_HISTORY: list[dict[str, Any]] = []
_LOCK = threading.Lock()
_CLIENT: Any = None


def state_dir() -> Path:
    return Path(os.environ.get("IM_CHAT_STATE_DIR") or ROOT)


def client() -> Any:
    global _CLIENT
    with _LOCK:
        if _CLIENT is None:
            if not os.environ.get("ANTHROPIC_API_KEY"):
                raise RuntimeError("ANTHROPIC_API_KEY is not set.")
            _CLIENT = sr.Anthropic()
        return _CLIENT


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
        raise RuntimeError("Already provisioned.")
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
    q: queue.Queue[dict[str, Any] | None] = queue.Queue()
    record: dict[str, Any] = {
        "ts": time.time(), "question": question, "tenant": tenant, "user": user, "today": today,
        "doc_sets": selected, "session_id": None, "stop_reason": "running", "cost": None,
    }
    _HISTORY.append(record)

    def on_event(ev: dict[str, Any]) -> None:
        if ev["type"] == "session":
            record["session_id"] = ev["session_id"]
        elif ev["type"] == "final":
            record["stop_reason"] = ev["stop_reason"]
            cost = ((ev.get("usage") or {}).get("list_cost") or {}).get("amount")
            record["cost"] = float(cost) / 100 if cost is not None else None
        q.put(ev)

    def work() -> None:
        try:
            sr.run_session(
                client(), agent_id=agent, environment_id=env, stores=stores, question=question,
                title=f"ui-chat {tenant or '-'}/{user or '-'}", doc_paths=_doc_paths(selected),
                today=today if today else date.today(), tenant_id=tenant, user_id=user,
                budget=sr.budget_param(cents), mount_memq=bool(body.get("memq", True)),
                verbose=False, on_event=on_event,
            )
        except Exception as exc:
            record["stop_reason"] = "error"
            q.put({"type": "error", "message": f"{type(exc).__name__}: {exc}"})
        finally:
            q.put(None)

    threading.Thread(target=work, daemon=True).start()
    while True:
        ev = q.get()
        if ev is None:
            return
        yield ev


ROUTES = {
    "GET /api/chat/state": get_state,
    "GET /api/chat/stats": get_stats,
    "GET /api/chat/history": get_history,
    "POST /api/chat/provision": post_provision,
    "POST /api/chat2": post_chat,
}
