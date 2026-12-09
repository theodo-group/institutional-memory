import json
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import frontend.api.chat as chat  # noqa: E402


class FakeRunner:
    """Stands in for session_runner.run_session: answer turn, then a gated memory turn."""

    def __init__(self, fail_memory=False):
        self.calls = []
        self.gates: list[threading.Event] = []
        self.fail_memory = fail_memory

    def __call__(self, client, *, on_event, memory_mode, question, tenant_id=None, **kw):
        gate = threading.Event()
        self.gates.append(gate)
        self.calls.append({"question": question, "tenant": tenant_id, "mode": memory_mode})
        sid = f"sesn_{len(self.calls)}"
        on_event({"type": "session", "session_id": sid, "mounts": {}, "docs": [], "memq": False, "org_access": "read_only"})
        on_event({"type": "text", "text": f"answer to {question}"})
        if memory_mode == "inline":
            gate.wait(5)
            on_event({"type": "final", "session_id": sid, "stop_reason": "end_turn", "usage": None, "memory_writes": 1})
            return NS(session_id=sid)
        on_event({"type": "answer_done", "session_id": sid, "stop_reason": "end_turn", "answer_elapsed": 1.0,
                  "memory_pending": True})
        on_event({"type": "memory_phase", "status": "start", "session_id": sid})
        on_event({"type": "tool_use", "phase": "memory", "name": "write", "memory_write": "/mnt/memory/x/a.md"})
        on_event({"type": "memory_phase", "status": "progress", "session_id": sid, "writes": 1})
        gate.wait(5)
        if self.fail_memory:
            raise RuntimeError("memory turn exploded")
        on_event({"type": "memory_phase", "status": "done", "session_id": sid, "writes": 1, "elapsed": 2.0,
                  "summary": "1 fact", "store_stats": {"tenant": {"files": 1}}})
        on_event({"type": "final", "session_id": sid, "stop_reason": "end_turn", "usage": None, "memory_writes": 1})
        return NS(session_id=sid)


@pytest.fixture
def env(tmp_path, monkeypatch):
    (tmp_path / ".stores.json").write_text(json.dumps(
        {"org": "ms_org", "tenants": {"acme": "ms_acme", "globex": "ms_globex"}, "users": {}}))
    (tmp_path / ".agent_id").write_text("agent")
    (tmp_path / ".environment_id").write_text("env")
    monkeypatch.setenv("IM_CHAT_STATE_DIR", str(tmp_path))
    monkeypatch.setattr(chat, "client", lambda: NS(beta=NS(sessions=NS(retrieve=lambda sid: NS(status="idle")))))
    monkeypatch.setattr(chat, "_JOBS", {})
    monkeypatch.setattr(chat, "_BUSY", {})
    runner = FakeRunner()
    monkeypatch.setattr(chat.sr, "run_session", runner)
    yield runner, tmp_path
    for g in runner.gates:
        g.set()


def _req(**body):
    return NS(body={"question": "Q", "tenant": "acme", **body}, query={})


def _wait(pred, timeout=5):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.01)
    return False


def test_deferred_answer_stream_closes_at_answer_done_while_memory_runs(env):
    runner, _ = env
    events = list(chat.post_chat(_req()))
    assert [e["type"] for e in events] == ["session", "text", "answer_done"]
    assert events[-1]["job"]
    status = chat.get_memory_status(NS(query={}))
    assert status["busy"] and status["active"][0]["status"] == "memory"
    runner.gates[0].set()
    replay = list(chat.get_memory_events(NS(query={"session": "sesn_1"})))
    kinds = [(e["type"], e.get("status")) for e in replay]
    assert ("memory_phase", "start") in kinds and ("memory_phase", "done") in kinds
    assert replay[-1]["type"] == "memory_job" and replay[-1]["status"] == "done"
    assert replay[-1]["write_log"] == [{"name": "write", "path": "/mnt/memory/x/a.md"}]
    assert not chat.get_memory_status(NS(query={}))["busy"]
    assert chat._BUSY == {}


def test_next_question_on_same_store_is_queued_until_memory_phase_finishes(env):
    runner, _ = env
    list(chat.post_chat(_req()))
    got = []
    t = threading.Thread(target=lambda: got.extend(chat.post_chat(_req(question="Q2"))), daemon=True)
    t.start()
    assert _wait(lambda: got and got[0]["type"] == "queued")
    time.sleep(0.2)
    assert len(runner.calls) == 1
    runner.gates[0].set()
    assert _wait(lambda: len(runner.calls) == 2)
    t.join(5)
    assert [e["type"] for e in got] == ["queued", "session", "text", "answer_done"]


def test_other_tenant_without_docs_is_not_queued(env):
    runner, _ = env
    list(chat.post_chat(_req()))
    events = list(chat.post_chat(_req(tenant="globex")))
    assert events[0]["type"] == "session"
    assert len(runner.calls) == 2


def test_memory_failure_keeps_answer_and_releases_stores(env, monkeypatch):
    runner, _ = env
    runner.fail_memory = True
    events = list(chat.post_chat(_req()))
    assert events[1] == {"type": "text", "text": "answer to Q"}
    runner.gates[0].set()
    replay = list(chat.get_memory_events(NS(query={"session": "sesn_1"})))
    err = [e for e in replay if e.get("status") == "error"]
    assert err and "exploded" in err[0]["error"]
    assert replay[-1]["status"] == "error"
    assert chat._BUSY == {}
    assert chat.get_history(None)["history"][0]["memory_status"] == "error"


def test_closing_the_tab_does_not_stop_the_memory_phase(env):
    runner, tmp = env
    gen = chat.post_chat(_req())
    assert next(gen)["type"] == "session"
    gen.close()
    assert _wait(lambda: (tmp / chat.JOBS_FILE).exists())
    assert json.loads((tmp / chat.JOBS_FILE).read_text()) == {"sesn_1": ["ms_acme"]}
    runner.gates[0].set()
    job = next(iter(chat._JOBS.values()))
    assert _wait(lambda: job["finished"])
    assert job["status"] == "done" and job["writes"] == 1
    assert not (tmp / chat.JOBS_FILE).exists()


def test_inline_mode_streams_everything_on_the_answer_stream(env):
    runner, _ = env
    runner_gate = threading.Thread(target=lambda: _wait(lambda: runner.gates) and runner.gates[0].set(), daemon=True)
    runner_gate.start()
    events = list(chat.post_chat(_req(memory_mode="inline")))
    assert [e["type"] for e in events] == ["session", "text", "final"]
    assert runner.calls[0]["mode"] == "inline"


def test_memory_turn_from_previous_server_process_blocks_until_idle(env, monkeypatch):
    runner, tmp = env
    (tmp / chat.JOBS_FILE).write_text(json.dumps({"sesn_old": ["ms_acme"]}))
    states = iter(["running", "running", "idle"])
    monkeypatch.setattr(chat, "client", lambda: NS(beta=NS(sessions=NS(retrieve=lambda sid: NS(status=next(states, "idle"))))))
    monkeypatch.setattr(chat._COND, "wait", lambda timeout=None: time.sleep(0.01))
    runner_gate = threading.Thread(target=lambda: _wait(lambda: runner.gates) and runner.gates[0].set(), daemon=True)
    runner_gate.start()
    events = list(chat.post_chat(_req()))
    assert events[0]["type"] == "queued" and events[0]["waiting_for"] == ["sesn_old"]
    assert events[1]["type"] == "session"


def test_bad_memory_mode_is_rejected(env):
    events = list(chat.post_chat(_req(memory_mode="later")))
    assert events[0]["type"] == "error"
