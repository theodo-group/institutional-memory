import http.client
import json
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

import frontend.server as server
from frontend.api import curator as curator_api

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def port():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield httpd.server_address[1]
    httpd.shutdown()
    httpd.server_close()


def call(port, method, path, headers=None, body=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.putrequest(method, path, skip_host=True)
    hdrs = {"Host": f"127.0.0.1:{port}", **(headers or {})}
    data = json.dumps(body).encode() if body is not None else b""
    if data:
        hdrs["Content-Length"] = str(len(data))
    for k, v in hdrs.items():
        conn.putheader(k, v)
    conn.endheaders(data or None)
    resp = conn.getresponse()
    payload = resp.read()
    conn.close()
    return resp.status, payload


@pytest.mark.parametrize("path", [
    "/../.env", "/..%2f.env", "/%2e%2e/.env", "/../prompts.py", "/../.stores.json", "//etc/passwd",
    "/server.py", "/apikit.py", "/api/../server.py", "/__pycache__/x.pyc", "/panels/../../README.md",
])
def test_static_serving_never_leaves_frontend_or_serves_python(port, path):
    status, payload = call(port, "GET", path)
    assert status == 404, (path, payload[:80])


def test_static_serves_the_shell(port):
    status, payload = call(port, "GET", "/")
    assert status == 200 and b"<html" in payload.lower()


@pytest.mark.parametrize("method,path", [
    ("POST", "/api/memories/reset"), ("DELETE", "/api/memories/mem_x"), ("POST", "/api/curator/restore"),
    ("POST", "/api/curator/run"), ("POST", "/api/evals/start"), ("POST", "/api/chat2"), ("POST", "/api/setup"),
])
def test_cross_origin_state_changes_are_refused_before_routing(port, method, path):
    for origin in ("http://evil.example", "null", f"http://127.0.0.1:{port + 1}", f"https://127.0.0.1:{port}"):
        status, payload = call(port, method, path, {"Origin": origin}, body={})
        assert status == 403, (origin, payload[:80])


def test_dns_rebinding_host_is_refused_for_api_reads_and_writes(port):
    for method in ("GET", "POST"):
        status, _ = call(port, method, "/api/dev/routes", {"Host": f"evil.example:{port}"})
        assert status == 403
    status, _ = call(port, "GET", "/api/dev/routes")
    assert status == 200


@pytest.mark.parametrize("path", ["../.env", "/etc/passwd", "snapshots/../.stores.json", "evals/thresholds.json"])
def test_restore_snapshot_path_is_confined_to_snapshots(path):
    with pytest.raises(ValueError):
        curator_api._safe_snapshot(path)


@pytest.mark.parametrize("store_id", ["..", "../..", "a/b", "../evals/results"])
def test_snapshot_listing_rejects_traversing_store_ids(store_id):
    with pytest.raises(ValueError):
        curator_api.list_snapshots(store_id)


def test_refused_request_body_is_not_replayed_as_a_second_request(port):
    # A refused cross-origin POST must not leave its body on a keep-alive connection, where it
    # would be parsed as a new request that carries no Origin header and so passes the CSRF guard.
    import socket

    smuggled = f"GET /api/dev/routes HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode()
    head = (f"POST /api/memories/reset HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nOrigin: http://evil.example\r\n"
            f"Content-Type: text/plain\r\nContent-Length: {len(smuggled)}\r\n\r\n").encode()
    sock = socket.create_connection(("127.0.0.1", port), timeout=3)
    sock.sendall(head + smuggled)
    received = b""
    try:
        while chunk := sock.recv(65536):
            received += chunk
    except OSError:
        pass
    sock.close()
    assert received.startswith(b"HTTP/1.1 403")
    assert received.count(b"HTTP/1.1 ") == 1, "the refused request's body was served as a second request"
