"""
Local test UI for the Institutional Memory Agent.

Chat with the agent in Managed Agents sessions and watch its memory store
change live while it works. Standard library only, plus the SDK and
python-dotenv already listed in requirements.txt.

Usage (from the repo root):
    .venv/bin/python frontend/server.py          # http://127.0.0.1:8765
    .venv/bin/python frontend/server.py --port 9000

The API key is read from the environment, or from a .env file at the repo
root (ANTHROPIC_API_KEY=sk-ant-...).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import traceback
from datetime import date
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = Path(__file__).resolve().parent

# The session scripts and create_agent.py use paths relative to the repo root.
os.chdir(REPO_ROOT)
sys.path.insert(0, str(REPO_ROOT))
load_dotenv(REPO_ROOT / ".env")

from anthropic import Anthropic  # noqa: E402

ID_FILES = {
    "agent_id": ".agent_id",
    "environment_id": ".environment_id",
    "memory_store_id": ".memory_store_id",
}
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

_client: Anthropic | None = None
_client_lock = threading.Lock()
# memory id -> (sha256, content); avoids refetching unchanged memories on every poll
_content_cache: dict[str, tuple[str, str]] = {}


def client() -> Anthropic:
    global _client
    with _client_lock:
        if _client is None:
            if not os.environ.get("ANTHROPIC_API_KEY"):
                raise ApiError("ANTHROPIC_API_KEY is not set (environment or .env).")
            _client = Anthropic()
        return _client


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def read_ids() -> dict[str, str | None]:
    ids = {}
    for key, filename in ID_FILES.items():
        path = REPO_ROOT / filename
        ids[key] = path.read_text().strip() if path.exists() else None
    return ids


def require_ids() -> dict[str, str]:
    ids = read_ids()
    missing = [ID_FILES[k] for k, v in ids.items() if not v]
    if missing:
        raise ApiError(f"Missing {', '.join(missing)}. Run setup first.", 409)
    return ids  # type: ignore[return-value]


def doc_files(doc_set: str) -> list[Path]:
    return sorted((REPO_ROOT / "synthetic-data" / doc_set).glob("*.md"))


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


def api_status(_body: dict) -> dict:
    ids = read_ids()
    return {
        "api_key": bool(os.environ.get("ANTHROPIC_API_KEY")),
        **ids,
        "console_url": (
            f"https://platform.claude.com/memory-stores/{ids['memory_store_id']}"
            if ids["memory_store_id"]
            else None
        ),
        "docs": {s: [p.name for p in doc_files(s)] for s in DOC_SETS},
        "default_question": DEFAULT_QUESTION,
    }


def api_setup(_body: dict) -> dict:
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
    return api_status({})


def api_memories(_body: dict) -> dict:
    store_id = require_ids()["memory_store_id"]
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


def api_memory_versions(memory_id: str) -> dict:
    store_id = require_ids()["memory_store_id"]
    versions = []
    for v in client().beta.memory_stores.memory_versions.list(
        store_id, memory_id=memory_id, view="full"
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


def api_delete_memory(memory_id: str) -> dict:
    store_id = require_ids()["memory_store_id"]
    client().beta.memory_stores.memories.delete(memory_id, memory_store_id=store_id)
    _content_cache.pop(memory_id, None)
    return {"deleted": memory_id}


def api_reset_memory(_body: dict) -> dict:
    """Delete every memory in the store so the demo can start from a blank slate."""
    store_id = require_ids()["memory_store_id"]
    c = client()
    ids = [
        item.id
        for item in c.beta.memory_stores.memories.list(store_id, path_prefix="/", view="basic")
        if item.type == "memory"
    ]
    for memory_id in ids:
        c.beta.memory_stores.memories.delete(memory_id, memory_store_id=store_id)
        _content_cache.pop(memory_id, None)
    return {"deleted": len(ids)}


def api_interrupt(body: dict) -> dict:
    session_id = body.get("session_id")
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


def stream_chat(handler: "Handler", body: dict) -> None:
    """POST /api/chat: send a message and stream session events back as NDJSON."""
    ids = require_ids()
    question = (body.get("question") or "").strip()
    if not question:
        raise ApiError("question is required.")
    doc_set = body.get("docs") or "none"
    session_id = body.get("session_id")
    c = client()

    handler.send_response(HTTPStatus.OK)
    handler.send_header("Content-Type", "application/x-ndjson")
    handler.send_header("Cache-Control", "no-cache")
    handler.end_headers()

    def emit(obj: dict) -> None:
        handler.wfile.write((json.dumps(obj, default=str) + "\n").encode())
        handler.wfile.flush()

    try:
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
            emit({"type": "ui.session_created", "session_id": session_id})

        message = build_user_message(question, doc_set)
        with c.beta.sessions.events.stream(session_id) as stream:
            c.beta.sessions.events.send(
                session_id,
                events=[{"type": "user.message", "content": [{"type": "text", "text": message}]}],
            )
            for event in stream:
                summary = summarize_event(event)
                if summary:
                    emit(summary)
                if event.type in ("session.status_idle", "session.status_terminated"):
                    break
        emit({"type": "ui.done", "session_id": session_id})
    except (BrokenPipeError, ConnectionResetError):
        pass  # browser went away; the session keeps running server-side
    except Exception as exc:  # surface API errors in the transcript
        traceback.print_exc()
        try:
            emit({"type": "ui.error", "message": f"{type(exc).__name__}: {exc}"})
        except (BrokenPipeError, ConnectionResetError):
            pass


# ------------------------------------------------------------------- routing


class Handler(BaseHTTPRequestHandler):
    server_version = "MemoryAgentUI/1.0"

    def log_message(self, fmt, *args):  # keep the terminal quiet except errors
        if args and str(args[1]).startswith(("4", "5")):
            super().log_message(fmt, *args)

    def _json(self, obj: dict, status: int = 200) -> None:
        data = json.dumps(obj, default=str).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        return json.loads(self.rfile.read(length))

    def _dispatch(self, fn, *args) -> None:
        try:
            self._json(fn(*args))
        except ApiError as exc:
            self._json({"error": str(exc)}, exc.status)
        except Exception as exc:
            traceback.print_exc()
            self._json({"error": f"{type(exc).__name__}: {exc}"}, 500)

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            data = (FRONTEND_DIR / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        elif path == "/api/status":
            self._dispatch(api_status, {})
        elif path == "/api/memories":
            self._dispatch(api_memories, {})
        elif path.startswith("/api/memories/") and path.endswith("/versions"):
            self._dispatch(api_memory_versions, path.split("/")[3])
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            body = self._body()
        except json.JSONDecodeError:
            return self._json({"error": "invalid JSON"}, 400)
        if path == "/api/chat":
            try:
                stream_chat(self, body)
            except ApiError as exc:
                self._json({"error": str(exc)}, exc.status)
        elif path == "/api/setup":
            self._dispatch(api_setup, body)
        elif path == "/api/memories/reset":
            self._dispatch(api_reset_memory, body)
        elif path == "/api/interrupt":
            self._dispatch(api_interrupt, body)
        else:
            self._json({"error": "not found"}, 404)

    def do_DELETE(self):
        path = urlparse(self.path).path
        if path.startswith("/api/memories/"):
            self._dispatch(api_delete_memory, path.split("/")[3])
        else:
            self._json({"error": "not found"}, 404)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    server.daemon_threads = True
    print(f"Memory agent UI on http://127.0.0.1:{args.port}  (Ctrl-C to stop)")
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("  warning: ANTHROPIC_API_KEY is not set — add it to .env or export it")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
