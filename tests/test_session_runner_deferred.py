import sys
import threading
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import session_runner as sr  # noqa: E402


class TurnClient:
    """Fake client whose stream() serves one scripted event list per user turn."""

    def __init__(self, turns, gate=None):
        self._turns = list(turns)
        self.sent = []
        self.streams = 0
        self.gate = gate
        sessions = NS(create=self._create, retrieve=lambda sid: NS(usage=None))
        sessions.events = NS(stream=self._stream, send=self._send)
        self.beta = NS(sessions=sessions)

    def _create(self, **kwargs):
        resources = [
            NS(type="memory_store", memory_store_id=r["memory_store_id"], mount_path=f"/mnt/memory/{r['memory_store_id']}")
            for r in kwargs["resources"] if r["type"] == "memory_store"
        ]
        return NS(id="sesn_1", resources=resources)

    @contextmanager
    def _stream(self, session_id, **kwargs):
        self.streams += 1
        if self.streams > 1 and self.gate is not None:
            self.gate.wait(5)
        turn = self._turns.pop(0)
        if isinstance(turn, Exception):
            raise turn
        yield iter(turn)

    def _send(self, session_id, events):
        self.sent.append(events[0]["content"][0]["text"])


STORES = {"org": "ms_org", "tenants": {"acme": "ms_acme"}, "users": {"alice": "ms_alice"}}


def _run(turns, *, gate=None, **kwargs):
    client = TurnClient(turns, gate=gate)
    kwargs.setdefault("tenant_id", "acme")
    result = sr.run_session(
        client, agent_id="a", environment_id="e", stores=STORES, question="Q?", title="t",
        today=date(2026, 12, 9), verbose=False, report_stores=False, mount_memq=False, **kwargs,
    )
    return client, result


def _msg(text):
    return NS(type="agent.message", content=[NS(type="text", text=text)])


def _idle(reason="end_turn"):
    return NS(type="session.status_idle", stop_reason=NS(type=reason))


def _write(tid, path="/mnt/memory/ms_acme/prod.md"):
    return NS(type="agent.tool_use", id=tid, name="write", input={"path": path, "content": "x"})


ANSWER = [_msg("The answer."), _idle()]
MEMORY = [NS(type="user.message"), _write("w1"), _write("w2", "/mnt/memory/ms_acme/INDEX.md"),
          _msg("updated 2 facts"), _idle()]


def test_inline_is_default_and_single_turn():
    client, result = _run([ANSWER])
    assert len(client.sent) == 1
    assert sr.DEFERRED_MARKER not in client.sent[0]
    assert "Before finishing, save" in client.sent[0]
    assert result.memory_mode == "inline" and result.memory_status == "inline"
    assert result.answer == "The answer."


def test_unknown_memory_mode_is_rejected():
    with pytest.raises(ValueError):
        _run([ANSWER], memory_mode="later")


def test_deferred_runs_answer_then_memory_turn_in_same_session():
    client, result = _run([ANSWER, MEMORY], memory_mode="deferred")
    assert len(client.sent) == 2
    first, second = client.sent
    assert sr.DEFERRED_MARKER in first and "Before finishing, save" not in first
    assert "UPDATE memory" not in first
    assert second.startswith("MEMORY PHASE")
    assert "tenant" in second and "org" not in second.split("writable now:")[1].split(")")[0]
    assert result.answer == "The answer."
    assert result.memory_summary == "updated 2 facts"
    assert result.memory_status == "done"
    assert result.answer_phase_writes == 0
    assert [w["phase"] for w in result.memory_writes] == ["memory", "memory"]
    assert len(result.memory_phase_writes) == 2
    assert result.answer_elapsed is not None and result.memory_elapsed is not None
    assert result.answer_elapsed <= result.timings["total"]


def test_deferred_event_order_answer_done_before_memory_events():
    got = []
    _run([ANSWER, MEMORY], memory_mode="deferred", on_event=got.append)
    types = [(e["type"], e.get("status"), e.get("phase")) for e in got]
    i_done = types.index(("answer_done", None, None))
    i_start = types.index(("memory_phase", "start", None))
    assert i_done < i_start
    assert all(e.get("phase") is None for e in got[:i_done] if e["type"] in ("text", "tool_use", "status"))
    mem_tools = [e for e in got if e["type"] == "tool_use"]
    assert mem_tools and all(e["phase"] == "memory" for e in mem_tools)
    progress = [(e["writes"], e["steps"]) for e in got if e["type"] == "memory_phase" and e["status"] == "progress"]
    assert progress == [(1, 1), (2, 2)]
    done = next(e for e in got if e["type"] == "memory_phase" and e["status"] == "done")
    assert done["writes"] == 2 and done["summary"] == "updated 2 facts"
    assert got[-1]["type"] == "final" and got[-1]["memory_status"] == "done"
    answer_text = [e["text"] for e in got if e["type"] == "text" and "phase" not in e]
    assert answer_text == ["The answer."]


def test_on_answer_fires_before_memory_turn_starts():
    seen = {}

    client = TurnClient([ANSWER, MEMORY])

    def on_answer(res):
        seen["streams"] = client.streams
        seen["answer"] = res.answer
        seen["status"] = res.memory_status

    sr.run_session(client, agent_id="a", environment_id="e", stores=STORES, question="Q?", title="t",
                   today=date(2026, 12, 9), verbose=False, report_stores=False, mount_memq=False,
                   tenant_id="acme", memory_mode="deferred", on_answer=on_answer)
    assert seen == {"streams": 1, "answer": "The answer.", "status": "pending"}


def test_memory_turn_failure_keeps_answer():
    got = []
    _, result = _run([ANSWER, RuntimeError("stream died")], memory_mode="deferred", on_event=got.append)
    assert result.answer == "The answer."
    assert result.memory_status == "error"
    assert "stream died" in result.memory_error
    err = next(e for e in got if e["type"] == "memory_phase" and e["status"] == "error")
    assert "stream died" in err["error"]
    assert got[-1]["type"] == "final"


def test_memory_turn_not_end_turn_is_error():
    _, result = _run([ANSWER, [NS(type="user.message"), _idle("budget_reached")]], memory_mode="deferred")
    assert result.memory_status == "error" and result.memory_stop_reason == "budget_reached"


def test_memory_phase_skipped_when_nothing_writable():
    got = []
    client, result = _run([ANSWER], memory_mode="deferred", tenant_id=None, on_event=got.append)
    assert len(client.sent) == 1
    assert result.memory_status == "skipped"
    assert any(e["type"] == "memory_phase" and e["status"] == "skipped" for e in got)


def test_memory_phase_skipped_when_answer_hit_budget():
    client, result = _run([[_msg("partial"), _idle("budget_reached")]], memory_mode="deferred")
    assert len(client.sent) == 1
    assert result.memory_status == "skipped" and result.answer == "partial"


def test_stale_idle_before_memory_turn_starts_is_ignored():
    turn2 = [_idle(), NS(type="user.message"), _write("w1"), _msg("ok"), _idle()]
    _, result = _run([ANSWER, turn2], memory_mode="deferred")
    assert result.memory_summary == "ok" and len(result.memory_phase_writes) == 1


def test_write_during_answer_turn_is_counted():
    _, result = _run([[_write("w0"), _msg("A"), _idle()], MEMORY], memory_mode="deferred")
    assert result.answer_phase_writes == 1
    assert [w["phase"] for w in result.memory_writes] == ["answer", "memory", "memory"]


def test_start_session_returns_answer_before_memory_turn_finishes():
    gate = threading.Event()
    client = TurnClient([ANSWER, MEMORY], gate=gate)
    run = sr.start_session(client, agent_id="a", environment_id="e", stores=STORES, question="Q?", title="t",
                           today=date(2026, 12, 9), verbose=False, report_stores=False, mount_memq=False,
                           tenant_id="acme", memory_mode="deferred")
    answer = run.wait_answer(5)
    assert answer.answer == "The answer."
    assert not run.done.is_set()
    gate.set()
    final = run.wait(5)
    assert final.memory_status == "done" and final is answer


def test_start_session_surfaces_turn1_errors():
    client = TurnClient([RuntimeError("boom")])
    run = sr.start_session(client, agent_id="a", environment_id="e", stores=STORES, question="Q?", title="t",
                           today=date(2026, 12, 9), verbose=False, report_stores=False, mount_memq=False,
                           tenant_id="acme", memory_mode="deferred")
    with pytest.raises(RuntimeError):
        run.wait_answer(5)


def test_memory_diff_counts_added_and_updated_facts():
    def block(fid, status="active", sup="none"):
        subj = fid.split("@")[0]
        return ("```fact\n" f"id: {fid}\nsubject: {subj}\nclaim: c.\nsource: d.md\nauthority: policy\n"
                "effective_from: 2026-01-01\nvalid_until: open\nobserved_at: 2026-12-09\nconfidence: high\n"
                f"status: {status}\nsuperseded_by: {sup}\nscope: org\n" "```\n")
    before = {"org": {"/a.md": block("pol.x@2026-01-01"), "/INDEX.md": "i"}}
    after = {"org": {"/a.md": block("pol.x@2026-01-01", "superseded", "pol.x@2026-05-01") + block("pol.x@2026-05-01"),
                     "/INDEX.md": "i2", "/session-log.md": "- x"}}
    d = sr.memory_diff(before, after)
    assert d["facts_added"] == 1 and d["facts_updated"] == 1 and d["files_changed"] == 3
    assert d["scopes"]["org"]["added"] == ["pol.x@2026-05-01"]


def test_deferred_result_carries_memory_changes():
    client = TurnClient([ANSWER, MEMORY])
    snaps = iter([{"/a.md": ""}, {"/a.md": "changed"}])
    orig = sr.fetch_store
    sr.fetch_store = lambda c, sid: next(snaps)
    try:
        result = sr.run_session(client, agent_id="a", environment_id="e", stores=STORES, question="Q?", title="t",
                                today=date(2026, 12, 9), verbose=False, report_stores=False, mount_memq=False,
                                tenant_id="acme", memory_mode="deferred")
    finally:
        sr.fetch_store = orig
    assert result.memory_changes["files_changed"] == 1
