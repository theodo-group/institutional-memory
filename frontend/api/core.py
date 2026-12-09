"""Original test-UI endpoints: status, setup, memories, versions, delete, reset, interrupt, chat."""

from __future__ import annotations

import json
import os
import sys
from datetime import date
from pathlib import Path
from typing import Any, Iterator

from frontend.apikit import (
    REPO_ROOT,
    ApiError,
    client,
    read_ids,
    require_ids,
    resolve_store,
    stores,
)

DOC_SETS = ("round1", "round2")

# Same question and prompt framing as run_session_1.py / run_session_2.py.
DEFAULT_QUESTION = (
    "I just joined the company and I need read-only prod access to debug an "
    "issue tomorrow. What do I do? Be specific about the steps and the people "
    "I need to talk to."
)
RESOURCE_INSTRUCTIONS = {
    "default": (
        "This is your persistent institutional memory. Mounted at "
        "/mnt/memory/. Check it before starting. Record what you "
        "learn for future sessions."
    ),
    "round2": (
        "This is your persistent institutional memory. Some entries "
        "may be out of date — reconcile against the new documents in "
        "this session and UPDATE existing entries (don't just append)."
    ),
}
DOC_PREAMBLE = {
    "round1": (
        "I'm including our onboarding and policy documents below. Please:\n"
        "1. First, check your memory store at /mnt/memory/ to see what you've "
        "learned in previous sessions.\n"
        "2. Then read the documents below.\n"
        "3. Then answer the question.\n"
        "4. Before you finish, save anything worth remembering to /mnt/memory/.\n\n"
    ),
    "round2": (
        "I'm including some updated and new documents below. Some of them "
        "contradict things you learned in our previous session.\n\n"
        "Please:\n"
        "1. First, check your memory store at /mnt/memory/ to see what you "
        "already know.\n"
        "2. Read the new documents below.\n"
        "3. Reconcile conflicts — UPDATE memory entries to reflect the "
        "newer information. Note dates.\n"
        "4. Answer the question.\n"
        "5. If your answer differs from your previous answer, lead with what "
        "changed and why.\n\n"
    ),
}

# memory id -> (sha256, content); avoids refetching unchanged memories on every poll
_content_cache: dict[str, tuple[str, str]] = {}


def doc_files(doc_set: str) -> list[Path]:
    return sorted((REPO_ROOT / "synthetic-data" / doc_set).glob("*.md"))


def _parse_today(value: Any) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise ApiError(f"today must be YYYY-MM-DD, got {value!r}") from exc


def build_user_message(question: str, doc_set: str, today: date | None = None) -> str:
    # WARNING: the system prompt relies on a "Today's date: YYYY-MM-DD" line in the user message
    # to judge fact validity; without it the agent falls back to its training cutoff.
    from session_runner import _today_line

    today_line = _today_line(today or date.today())
    if doc_set not in DOC_SETS:
        return f"{today_line}\n\n{question}"
    blocks = [
        f"=====  DOCUMENT: {p.name}  =====\n{p.read_text()}" for p in doc_files(doc_set)
    ]
    return (
        DOC_PREAMBLE[doc_set]
        + "\n\n".join(blocks)
        + f"\n\n{today_line}"
        + "\n\n==================================================\n"
        + f"QUESTION: {question}"
    )


# ---------------------------------------------------------------- API handlers


def api_status(_req) -> dict:
    ids = read_ids()
    try:
        from session_runner import BUDGETS, DEFAULT_MAX_COST_CENTS
    except Exception:
        BUDGETS, DEFAULT_MAX_COST_CENTS = {}, 200
    return {
        "api_key": bool(os.environ.get("ANTHROPIC_API_KEY")),
        **ids,
        "stores": stores(),
        "budgets": BUDGETS,
        "default_max_cost_cents": DEFAULT_MAX_COST_CENTS,
        "today": date.today().isoformat(),
        "console_url": (
            f"https://platform.claude.com/memory-stores/{ids['memory_store_id']}"
            if ids["memory_store_id"]
            else None
        ),
        "docs": {s: [p.name for p in doc_files(s)] for s in DOC_SETS},
        "default_question": DEFAULT_QUESTION,
    }


def api_setup(_req) -> dict:
    if all(read_ids().values()):
        raise ApiError("Already set up: .agent_id, .environment_id and .memory_store_id exist.", 409)
    client()  # fail early with a clear message if the key is missing
    import create_agent

    # create_agent.main() parses sys.argv; don't let it see this server's --port flag.
    saved_argv = sys.argv
    sys.argv = ["create_agent.py"]
    try:
        create_agent.main()
    finally:
        sys.argv = saved_argv
    return api_status(None)


def api_memories(req) -> dict:
    store_id = resolve_store(req.query.get("store"))
    c = client()
    items = []
    for item in c.beta.memory_stores.memories.list(store_id, path_prefix="/", view="basic"):
        if item.type != "memory":
            continue
        cached = _content_cache.get(item.id)
        if cached and cached[0] == item.content_sha256:
            content = cached[1]
        else:
            full = c.beta.memory_stores.memories.retrieve(
                item.id, memory_store_id=store_id, view="full"
            )
            content = full.content or ""
            _content_cache[item.id] = (item.content_sha256, content)
        items.append(
            {
                "id": item.id,
                "path": item.path,
                "sha": item.content_sha256,
                "size": item.content_size_bytes,
                "updated_at": item.updated_at.isoformat(),
                "created_at": item.created_at.isoformat(),
                "content": content,
            }
        )
    items.sort(key=lambda m: m["path"])
    return {"memory_store_id": store_id, "memories": items}


def api_memory_versions(req) -> dict:
    store_id = resolve_store(req.query.get("store"))
    versions = []
    for v in client().beta.memory_stores.memory_versions.list(
        store_id, memory_id=req.params["id"], view="full"
    ):
        actor = v.created_by
        versions.append(
            {
                "id": v.id,
                "operation": v.operation,
                "created_at": v.created_at.isoformat(),
                "path": v.path,
                "content": v.content,
                "actor": getattr(actor, "type", None),
                "session_id": getattr(actor, "session_id", None),
                "redacted": v.redacted_at is not None,
            }
        )
    versions.sort(key=lambda v: v["created_at"])
    return {"versions": versions}


def api_delete_memory(req) -> dict:
    store_id = resolve_store(req.query.get("store"))
    memory_id = req.params["id"]
    client().beta.memory_stores.memories.delete(memory_id, memory_store_id=store_id)
    _content_cache.pop(memory_id, None)
    return {"deleted": memory_id}


def api_reset_memory(req) -> dict:
    """Delete every memory in the store so the demo can start from a blank slate."""
    from curator.safety import snapshot

    store_id = resolve_store((req.body or {}).get("store") or req.query.get("store"))
    c = client()
    # WARNING: always snapshot before wiping; restore with curator.safety.restore.
    snap = snapshot(c, store_id, "ui-reset")
    ids = [
        item.id
        for item in c.beta.memory_stores.memories.list(store_id, path_prefix="/", view="basic")
        if item.type == "memory"
    ]
    for memory_id in ids:
        c.beta.memory_stores.memories.delete(memory_id, memory_store_id=store_id)
        _content_cache.pop(memory_id, None)
    return {"deleted": len(ids), "snapshot": str(Path(snap).relative_to(REPO_ROOT)) if Path(snap).is_absolute() else str(snap)}


def api_add_store(req) -> dict:
    """Create a tenant or user store and record it in .stores.json (like create_agent.py --stores-only)."""
    import re

    from session_runner import create_store

    body = req.body or {}
    scope = body.get("scope")
    ident = str(body.get("id") or "").strip().lower()
    if scope not in ("tenant", "user"):
        raise ApiError("scope must be tenant or user.")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,39}", ident):
        raise ApiError("id must be 1-40 chars of a-z, 0-9, - or _.")
    data = stores()
    if not data.get("org"):
        raise ApiError("No org store yet. Run setup first.", 409)
    bucket = data["tenants" if scope == "tenant" else "users"]
    if ident in bucket:
        raise ApiError(f"{scope} {ident} already has a store.", 409)
    bucket[ident] = create_store(client(), str(body.get("prefix") or "im"), scope, ident)
    (REPO_ROOT / ".stores.json").write_text(json.dumps(data, indent=2) + "\n")
    return {"stores": data, "store_id": bucket[ident]}


def api_interrupt(req) -> dict:
    session_id = (req.body or {}).get("session_id")
    if not session_id:
        raise ApiError("session_id is required.")
    client().beta.sessions.events.send(session_id, events=[{"type": "user.interrupt"}])
    return {"ok": True}


def summarize_event(event) -> dict | None:
    """Turn a session stream event into a small JSON-friendly dict for the UI."""
    t = event.type
    if t == "agent.message":
        text = "".join(
            b.text for b in event.content if getattr(b, "type", None) == "text"
        )
        return {"type": t, "text": text}
    if t == "agent.tool_use":
        inp = event.input or {}
        raw = json.dumps(inp, default=str)
        return {
            "type": t,
            "id": event.id,
            "name": event.name,
            "input": inp,
            "memory": "/mnt/memory" in raw,
        }
    if t == "agent.tool_result":
        text = ""
        for block in event.content or []:
            if getattr(block, "type", None) == "text":
                text += block.text
        return {
            "type": t,
            "tool_use_id": event.tool_use_id,
            "is_error": bool(event.is_error),
            "text": text[:4000],
        }
    if t == "session.status_idle":
        return {"type": t, "stop_reason": getattr(event.stop_reason, "type", None)}
    if t == "session.error":
        err = event.error
        return {"type": t, "message": getattr(err, "message", None) or str(err)}
    if t in ("agent.thinking", "session.status_running", "session.status_terminated",
             "session.status_rescheduled", "agent.thread_context_compacted"):
        return {"type": t}
    return None


def stream_chat(req) -> Iterator[dict]:
    """POST /api/chat: send a message and stream session events back as NDJSON."""
    body = req.body or {}
    ids = require_ids()
    question = (body.get("question") or "").strip()
    if not question:
        raise ApiError("question is required.")
    doc_set = body.get("docs") or "none"
    session_id = body.get("session_id")
    today = _parse_today(body.get("today"))
    c = client()

    if not session_id:
        session = c.beta.sessions.create(
            agent=ids["agent_id"],
            environment_id=ids["environment_id"],
            title=body.get("title") or f"Test UI — {question[:50]}",
            resources=[
                {
                    "type": "memory_store",
                    "memory_store_id": ids["memory_store_id"],
                    "access": "read_write",
                    "instructions": RESOURCE_INSTRUCTIONS.get(
                        doc_set, RESOURCE_INSTRUCTIONS["default"]
                    ),
                }
            ],
        )
        session_id = session.id
        yield {"type": "ui.session_created", "session_id": session_id}

    message = build_user_message(question, doc_set, today)
    with c.beta.sessions.events.stream(session_id) as stream:
        c.beta.sessions.events.send(
            session_id,
            events=[{"type": "user.message", "content": [{"type": "text", "text": message}]}],
        )
        for event in stream:
            summary = summarize_event(event)
            if summary:
                yield summary
            if event.type in ("session.status_idle", "session.status_terminated"):
                break
    yield {"type": "ui.done", "session_id": session_id}


ROUTES = {
    "GET /api/status": api_status,
    "POST /api/setup": api_setup,
    "GET /api/memories": api_memories,
    "GET /api/memories/{id}/versions": api_memory_versions,
    "DELETE /api/memories/{id}": api_delete_memory,
    "POST /api/memories/reset": api_reset_memory,
    "POST /api/stores": api_add_store,
    "POST /api/interrupt": api_interrupt,
    "POST /api/chat": stream_chat,
}
