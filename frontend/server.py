"""
Local test UI for the Institutional Memory Agent.

A stdlib HTTP server that serves the single-page shell in frontend/ and the
JSON/NDJSON routes declared by every frontend/api/*.py module (ROUTES dict).
Standard library only, plus the SDK and python-dotenv already listed in
requirements.txt.

Usage (from the repo root):
    .venv/bin/python frontend/server.py               # http://127.0.0.1:8765, hot reload on
    .venv/bin/python frontend/server.py --port 9000
    .venv/bin/python frontend/server.py --no-reload

Hot reload: a supervisor process restarts the server when any repo *.py file
changes (deferred while a chat/run stream is open), and the page live-reloads
through /api/dev/events when anything under frontend/ changes.

The API key is read from the environment, or from a .env file at the repo
root (ANTHROPIC_API_KEY=sk-ant-...).
"""

from __future__ import annotations

import argparse
import importlib
import inspect
import json
import mimetypes
import os
import re
import subprocess
import sys
import threading
import time
import traceback
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlparse

REPO_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = Path(__file__).resolve().parent

# The session scripts and create_agent.py use paths relative to the repo root.
os.chdir(REPO_ROOT)
sys.path.insert(0, str(REPO_ROOT))

CHILD_ENV = "IM_UI_CHILD"
RESTART_CODE = 3
POLL_SECONDS = 0.5
MAX_DEFER_SECONDS = 900
SKIP_DIRS = {".venv", "__pycache__", ".git", "node_modules", ".claude", "outputs", "snapshots"}
BOOT_ID = uuid.uuid4().hex[:8]


# ------------------------------------------------------------------ watching


def _walk(root: Path, suffixes: tuple[str, ...] | None) -> dict[str, float]:
    out: dict[str, float] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for name in filenames:
            if suffixes and not name.endswith(suffixes):
                continue
            if name.startswith(".") or name.endswith("~"):
                continue
            p = os.path.join(dirpath, name)
            try:
                out[p] = os.stat(p).st_mtime
            except OSError:
                pass
    return out


def _loaded_py() -> dict[str, float]:
    """Repo modules this server has imported, plus frontend/**/*.py (new API modules)."""
    root, venv = str(REPO_ROOT) + os.sep, str(REPO_ROOT / ".venv")
    files = {str(FRONTEND_DIR / p) for p in _walk(FRONTEND_DIR, (".py",))}
    for mod in list(sys.modules.values()):
        f = getattr(mod, "__file__", None)
        if f and f.startswith(root) and not f.startswith(venv) and f.endswith(".py"):
            files.add(f)
    out = {}
    for f in files:
        try:
            out[f] = os.stat(f).st_mtime
        except OSError:
            out[f] = -1.0
    return out


def _changed(old: dict[str, float], new: dict[str, float]) -> list[str]:
    return [p for p in new.keys() | old.keys() if old.get(p) != new.get(p)]


def supervise(argv: list[str]) -> None:
    """Run the real server as a child and restart it on *.py changes."""
    while True:
        env = {**os.environ, CHILD_ENV: "1", CHILD_ENV + "_SINCE": str(time.time())}
        child = subprocess.Popen([sys.executable, *argv], env=env)
        try:
            code = child.wait()
        except KeyboardInterrupt:
            child.terminate()
            try:
                child.wait(5)
            except subprocess.TimeoutExpired:
                child.kill()
            return
        if code == RESTART_CODE:
            print("  ↻ reloading server")
            continue
        print(f"  server exited with code {code}; waiting for a *.py change to restart")
        snap = _walk(REPO_ROOT, (".py",))
        try:
            while not _changed(snap, _walk(REPO_ROOT, (".py",))):
                time.sleep(POLL_SECONDS)
        except KeyboardInterrupt:
            return


class Watcher(threading.Thread):
    """In the child: track frontend/** for the browser and *.py for a deferred restart."""

    def __init__(self, server: "ThreadingHTTPServer", reload_py: bool):
        super().__init__(daemon=True)
        self.server = server
        self.reload_py = reload_py
        self.cond = threading.Condition()
        self.seq = 0
        self.events: list[tuple[int, dict]] = []
        self.active_streams = 0
        self.restart_pending = False

    def publish(self, event: dict) -> None:
        with self.cond:
            self.seq += 1
            self.events.append((self.seq, event))
            self.events = self.events[-50:]
            self.cond.notify_all()

    def stream_opened(self) -> None:
        with self.cond:
            self.active_streams += 1

    def stream_closed(self) -> None:
        with self.cond:
            self.active_streams -= 1
            self.cond.notify_all()

    def run(self) -> None:
        fe = _walk(FRONTEND_DIR, None)
        py = _loaded_py() if self.reload_py else {}
        since = float(os.environ.get(CHILD_ENV + "_SINCE") or 0)
        now = time.time()
        if since and any(since < m <= now for m in py.values()):
            py = {}  # a file changed while this child was booting; restart once more
        while True:
            time.sleep(POLL_SECONDS)
            new_fe = {k: v for k, v in _walk(FRONTEND_DIR, None).items() if not k.endswith((".py", ".pyc"))}
            for path in _changed({k: v for k, v in fe.items() if not k.endswith((".py", ".pyc"))}, new_fe):
                rel = os.path.relpath(path, FRONTEND_DIR).replace(os.sep, "/")
                kind = "css" if rel.endswith(".css") else "panel" if rel.startswith("panels/") and rel.endswith(".js") else "full"
                self.publish({"type": "reload", "kind": kind, "path": rel, "removed": path not in new_fe})
            fe = new_fe
            if not self.reload_py:
                continue
            new_py = _loaded_py()
            changed = [p for p in _changed(py, new_py) if p in py or p.startswith(str(FRONTEND_DIR))]
            py = new_py
            if changed and not self.restart_pending:
                self.restart_pending = True
                rels = [os.path.relpath(p, REPO_ROOT) for p in changed][:3]
                print(f"  ↻ change in {', '.join(rels)}")
                threading.Thread(target=self._restart_when_idle, daemon=True).start()

    def _restart_when_idle(self) -> None:
        with self.cond:
            if self.active_streams:
                print(f"  ↻ restart deferred until {self.active_streams} open stream(s) finish")
                self.publish({"type": "restart_pending", "streams": self.active_streams})
            deadline = time.time() + MAX_DEFER_SECONDS
            while self.active_streams and time.time() < deadline:
                self.cond.wait(1)
            if self.active_streams:
                print(f"  warning: {self.active_streams} stream(s) still open after {MAX_DEFER_SECONDS}s; restarting anyway")
        self.publish({"type": "restarting"})
        time.sleep(0.3)
        os._exit(RESTART_CODE)


WATCHER: Watcher | None = None


# ------------------------------------------------------------------- routing


class Req:
    """What an API route function receives."""

    def __init__(self, handler: "Handler", method: str, path: str, query: dict, body: dict, params: dict):
        self.handler = handler
        self.method = method
        self.path = path
        self.query = query
        self.body = body
        self.params = params


Route = tuple[str, "re.Pattern[str]", object, str]
ROUTES: list[Route] = []
API_ERRORS: dict[str, str] = {}


def _compile(path: str) -> "re.Pattern[str]":
    pattern = re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", path.rstrip("/") or "/")
    return re.compile(f"^{pattern}/?$")


def load_api_modules() -> None:
    from frontend import apikit  # noqa: F401  (one shared ApiError class for every module)

    seen: dict[str, str] = {}
    for file in sorted((FRONTEND_DIR / "api").glob("*.py")):
        name = file.stem
        if name.startswith("_"):
            continue
        try:
            mod = importlib.import_module(f"frontend.api.{name}")
        except Exception as exc:
            traceback.print_exc()
            API_ERRORS[name] = f"{type(exc).__name__}: {exc}"
            continue
        for key, fn in (getattr(mod, "ROUTES", None) or {}).items():
            method, _, path = key.partition(" ")
            method = method.upper()
            if f"{method} {path}" in seen:
                print(f"  warning: {method} {path} from {name} shadowed by {seen[f'{method} {path}']}")
                continue
            seen[f"{method} {path}"] = name
            ROUTES.append((method, _compile(path), fn, name))
    # Static paths before parameterised ones so /api/x/reset beats /api/x/{id}.
    ROUTES.sort(key=lambda r: r[1].pattern.count("(?P<"))


def match(method: str, path: str):
    allowed = False
    for m, rx, fn, _ in ROUTES:
        hit = rx.match(path)
        if hit:
            if m == method:
                return fn, hit.groupdict()
            allowed = True
    return ("405" if allowed else None), {}


def dev_panels() -> dict:
    panels = []
    for js in sorted((FRONTEND_DIR / "panels").glob("*.js")):
        if js.name.startswith("_"):
            continue
        css = js.with_suffix(".css")
        panels.append({
            "id": js.stem,
            "js": f"/panels/{js.name}",
            "css": f"/panels/{css.name}" if css.exists() else None,
            "v": int(js.stat().st_mtime),
        })
    return {"panels": panels, "boot": BOOT_ID, "api_errors": API_ERRORS}


def dev_routes() -> dict:
    return {"routes": [{"method": m, "path": rx.pattern, "module": mod} for m, rx, _, mod in ROUTES]}


STATIC_TYPES = {".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml",
                ".html": "text/html", ".json": "application/json", ".md": "text/markdown"}


class Handler(BaseHTTPRequestHandler):
    server_version = "MemoryAgentUI/2.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # keep the terminal quiet except errors
        if len(args) > 1 and str(args[1]).startswith(("4", "5")):
            super().log_message(fmt, *args)

    def _send(self, status: int, data: bytes, ctype: str, extra: dict | None = None) -> None:
        self.send_response(status)
        if getattr(self, "_unread_body", False):
            # WARNING: never keep a connection alive with an unread request body on it. The body of a
            # refused cross-origin POST would be parsed as a new request that has no Origin header,
            # which walks straight through the CSRF guard.
            self.close_connection = True
            self.send_header("Connection", "close")
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _json(self, obj, status: int = 200) -> None:
        self._send(status, json.dumps(obj, default=str).encode(), "application/json")

    def _host_ok(self) -> bool:
        # WARNING: DNS-rebinding guard; only loopback host names may reach the API.
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
        return host in ("127.0.0.1", "localhost", "::1")

    def _origin_ok(self) -> bool:
        # WARNING: CSRF guard for state-changing requests. Browsers always send Origin on
        # cross-site POST/DELETE; a missing Origin (curl, scripts) is accepted.
        origin = self.headers.get("Origin")
        if not origin:
            return True
        return origin == f"http://{self.headers.get('Host')}"

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        raw = self.rfile.read(length)
        self._unread_body = "Transfer-Encoding" in self.headers
        data = json.loads(raw or b"{}")
        return data if isinstance(data, dict) else {"_": data}

    def _handle(self, method: str) -> None:
        url = urlparse(self.path)
        path = url.path
        self._unread_body = bool(self.headers.get("Content-Length", "0").strip() not in ("", "0")
                                 or "Transfer-Encoding" in self.headers)
        if not path.startswith("/api/"):
            if method in ("GET", "HEAD"):
                return self._static(path)
            return self._json({"error": "not found"}, 404)
        if not self._host_ok():
            return self._json({"error": "forbidden host"}, 403)
        if method not in ("GET", "HEAD") and not self._origin_ok():
            return self._json({"error": "cross-origin request refused"}, 403)
        if path == "/api/dev/events":
            return self._sse()
        if path == "/api/dev/panels":
            return self._json(dev_panels())
        if path == "/api/dev/routes":
            return self._json(dev_routes())
        fn, params = match("GET" if method == "HEAD" else method, path)
        if fn is None:
            return self._json({"error": f"no route for {method} {path}"}, 404)
        if fn == "405":
            return self._json({"error": f"{method} not allowed on {path}"}, 405)
        try:
            body = self._body() if method not in ("GET", "HEAD") else {}
        except json.JSONDecodeError:
            return self._json({"error": "invalid JSON"}, 400)
        req = Req(self, method, path, dict(parse_qsl(url.query)), body, params)
        try:
            result = fn(req)
            if inspect.isgenerator(result):
                return self._stream(result)
            if result is None:
                return None
            self._json(result)
        except Exception as exc:
            self._error(exc)

    def _error(self, exc: Exception) -> None:
        from frontend.apikit import ApiError

        if isinstance(exc, ApiError):
            status = exc.status
        elif isinstance(exc, PermissionError):
            status = 403
        elif isinstance(exc, (KeyError, FileNotFoundError, LookupError)):
            status = 404
        elif isinstance(exc, ValueError):
            status = 400
        else:
            status = 500
            traceback.print_exc()
        msg = str(exc.args[0]) if isinstance(exc, KeyError) and exc.args else str(exc)
        self._json({"error": msg or type(exc).__name__}, status)

    def _stream(self, gen) -> None:
        """Generator route: each yielded dict becomes one NDJSON line."""
        if WATCHER:
            WATCHER.stream_opened()
        started = False
        try:
            first = next(gen, None)
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/x-ndjson")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            started = True
            if first is not None:
                self._line(first)
            for item in gen:
                self._line(item)
        except (BrokenPipeError, ConnectionResetError):
            pass  # browser went away; the session keeps running server-side
        except Exception as exc:
            if not started:
                self._error(exc)
            else:
                traceback.print_exc()
                try:
                    self._line({"type": "ui.error", "message": f"{type(exc).__name__}: {exc}"})
                except (BrokenPipeError, ConnectionResetError):
                    pass
        finally:
            gen.close()
            if WATCHER:
                WATCHER.stream_closed()

    def _line(self, obj) -> None:
        self.wfile.write((json.dumps(obj, default=str) + "\n").encode())
        self.wfile.flush()

    def _sse(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

        def send(event: dict) -> None:
            self.wfile.write(f"data: {json.dumps(event)}\n\n".encode())
            self.wfile.flush()

        try:
            send({"type": "hello", "boot": BOOT_ID})
            if not WATCHER:
                while True:
                    time.sleep(15)
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
            with WATCHER.cond:
                seq = WATCHER.seq
            while True:
                with WATCHER.cond:
                    WATCHER.cond.wait(15)
                    pending = [e for s, e in WATCHER.events if s > seq]
                    seq = WATCHER.seq
                for event in pending:
                    send(event)
                if not pending:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass

    def _static(self, path: str) -> None:
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        target = (FRONTEND_DIR / rel).resolve()
        if (
            FRONTEND_DIR not in target.parents
            or not target.is_file()
            or target.suffix in (".py", ".pyc")
            or any(part.startswith((".", "__")) for part in target.relative_to(FRONTEND_DIR).parts)
        ):
            return self._json({"error": "not found"}, 404)
        ctype = STATIC_TYPES.get(target.suffix) or mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype == "application/json":
            ctype += "; charset=utf-8"
        self._send(200, target.read_bytes(), ctype)

    def do_GET(self):
        self._handle("GET")

    def do_HEAD(self):
        self._handle("HEAD")

    def do_POST(self):
        self._handle("POST")

    def do_PUT(self):
        self._handle("PUT")

    def do_PATCH(self):
        self._handle("PATCH")

    def do_DELETE(self):
        self._handle("DELETE")


def serve(port: int, reload: bool) -> None:
    global WATCHER
    from dotenv import load_dotenv

    load_dotenv(REPO_ROOT / ".env")
    load_api_modules()
    ThreadingHTTPServer.allow_reuse_address = True
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    WATCHER = Watcher(server, reload_py=reload)
    WATCHER.start()
    if not os.environ.get(CHILD_ENV + "_QUIET"):
        print(f"Memory agent UI on http://127.0.0.1:{port}  ({len(ROUTES)} routes, "
              f"{'hot reload' if reload else 'no reload'}; Ctrl-C to stop)")
        for name, err in API_ERRORS.items():
            print(f"  warning: frontend/api/{name}.py failed to load: {err}")
        if not os.environ.get("ANTHROPIC_API_KEY"):
            print("  warning: ANTHROPIC_API_KEY is not set — add it to .env or export it")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--reload", dest="reload", action="store_true", default=True,
                        help="restart on *.py changes and live-reload the page (default)")
    parser.add_argument("--no-reload", dest="reload", action="store_false")
    args = parser.parse_args()
    if args.reload and not os.environ.get(CHILD_ENV):
        return supervise([os.path.abspath(__file__), *sys.argv[1:]])
    serve(args.port, args.reload)


if __name__ == "__main__":
    main()
