import sys
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import session_runner as sr  # noqa: E402


class FakeClient:
    def __init__(self, events):
        self._events = events
        self.sent = []
        self.created = None
        sessions = NS(create=self._create, retrieve=lambda sid: NS(usage=None))
        sessions.events = NS(stream=self._stream, send=self._send)
        self.beta = NS(sessions=sessions)

    def _create(self, **kwargs):
        self.created = kwargs
        resources = [
            NS(type="memory_store", memory_store_id=r["memory_store_id"], mount_path=f"/mnt/memory/{r['memory_store_id']}")
            for r in kwargs["resources"] if r["type"] == "memory_store"
        ]
        return NS(id="sesn_1", resources=resources)

    @contextmanager
    def _stream(self, session_id, **kwargs):
        self.stream_kwargs = kwargs
        yield iter(self._events)

    def _send(self, session_id, events):
        self.sent.append(events)


def _run(events, **kwargs):
    client = FakeClient(events)
    stores = {"org": "ms_org", "tenants": {"acme": "ms_acme", "globex": "ms_globex"}, "users": {}}
    result = sr.run_session(
        client, agent_id="a", environment_id="e", stores=stores, question="Q?", title="t",
        today=date(2026, 12, 9), verbose=False, report_stores=False, mount_memq=False, **kwargs,
    )
    return client, result


def _msg(text):
    return NS(type="agent.message", content=[NS(type="text", text=text)])


def test_stream_closed_before_idle_is_not_silent():
    _, result = _run([_msg("partial")])
    assert result.answer == "partial"
    assert result.stop_reason == "stream_closed"


def test_session_error_is_recorded_and_idle_stop_reason_kept():
    events = [
        NS(type="session.error", error="model overloaded"),
        NS(type="session.status_idle", stop_reason=NS(type="retries_exhausted")),
        _msg("never read"),
    ]
    _, result = _run(events)
    assert result.errors == ["model overloaded"]
    assert result.stop_reason == "retries_exhausted"
    assert result.answer == ""


def test_only_own_tenant_store_is_mounted_and_today_is_injected():
    client, _ = _run([NS(type="session.status_idle", stop_reason=NS(type="end_turn"))], tenant_id="acme")
    mounted = [r["memory_store_id"] for r in client.created["resources"]]
    assert mounted == ["ms_org", "ms_acme"]
    assert client.created["resources"][0]["access"] == "read_only"
    text = client.sent[0][0]["content"][0]["text"]
    assert "Today's date: 2026-12-09" in text
    assert "ms_globex" not in text


def test_unknown_tenant_is_rejected():
    with pytest.raises(KeyError):
        _run([], tenant_id="initech")


def test_tenant_store_aliasing_another_tenant_is_rejected():
    stores = {"org": "ms_org", "tenants": {"acme": "ms_same", "globex": "ms_same"}, "users": {}}
    with pytest.raises(RuntimeError):
        sr.build_resources(stores, tenant_id="acme", user_id=None, org_access="read_only")


def test_over_budget_flag_covers_per_file_limit(capsys):
    stats = sr.store_stats({"/INDEX.md": "x", "/big.md": "y" * 5000}, "user")
    assert stats["over_budget"]
    sr.print_store_report({"user:alice": stats})
    assert "OVER BUDGET" in capsys.readouterr().out


def test_tool_results_are_attached_to_matching_tool_use_and_truncated():
    long_output = "x" * (sr.TOOL_OUTPUT_MAX_CHARS + 50)
    events = [
        NS(type="agent.tool_use", id="tu_1", name="bash", input={"command": "python3 memq.py 'SELECT 1'"}),
        NS(type="agent.tool_use", id="tu_2", name="read", input={"file_path": "/mnt/memory/org/INDEX.md"}),
        NS(type="agent.tool_result", tool_use_id="tu_2", is_error=False,
           content=[NS(type="text", text="schema: im-facts/1")]),
        NS(type="agent.tool_result", tool_use_id="tu_1", is_error=True,
           content=[NS(type="text", text=long_output)]),
        NS(type="agent.tool_result", tool_use_id="tu_unknown", content=[NS(type="text", text="ignored")]),
        NS(type="agent.tool_use", id="tu_3", name="grep", input={"pattern": "x"}),
        NS(type="session.status_idle", stop_reason=NS(type="end_turn")),
    ]
    _, result = _run(events)
    by_id = {e["id"]: e for e in result.tool_events}
    assert by_id["tu_2"]["output"] == "schema: im-facts/1"
    assert by_id["tu_2"]["is_error"] is False
    assert by_id["tu_1"]["is_error"] is True
    assert by_id["tu_1"]["output"].startswith("x" * sr.TOOL_OUTPUT_MAX_CHARS)
    assert "[truncated 50 chars]" in by_id["tu_1"]["output"]
    assert "output" not in by_id["tu_3"]
    assert [e["name"] for e in result.tool_events] == ["bash", "read", "grep"]


def test_on_event_streams_text_tools_status_and_final():
    events = [
        _msg("hello"),
        NS(type="agent.tool_use", id="t1", name="read", input={"path": "/mnt/memory/ms_org/INDEX.md"}),
        NS(type="agent.tool_result", tool_use_id="t1", content=[NS(type="text", text="idx")], is_error=False),
        NS(type="agent.tool_use", id="t2", name="bash", input={"command": "python3 /mnt/session/uploads/tools/memq.py --check"}),
        NS(type="session.error", error="boom"),
        NS(type="session.status_idle", stop_reason=NS(type="end_turn")),
    ]
    got = []
    _run(events, on_event=got.append)
    kinds = [e["type"] for e in got]
    assert kinds == ["session", "text", "tool_use", "tool_result", "tool_use", "error", "status", "final"]
    assert got[0]["session_id"] == "sesn_1"
    assert got[2]["memory_read"] and not got[2]["memq"]
    assert got[4]["memq"]
    assert got[3]["output"] == "idx"
    assert got[-1]["stop_reason"] == "end_turn" and got[-1]["errors"] == ["boom"]


def test_on_event_live_store_stats_after_memory_write(monkeypatch):
    monkeypatch.setattr(sr, "fetch_store", lambda client, sid: {"/INDEX.md": "x" * 10})
    events = [
        NS(type="agent.tool_use", id="t1", name="write", input={"path": "/mnt/memory/ms_acme/a.md", "content": "c"}),
        NS(type="agent.tool_result", tool_use_id="t1", content=[], is_error=False),
        NS(type="session.status_idle", stop_reason=NS(type="end_turn")),
    ]
    got = []
    _run(events, on_event=got.append, tenant_id="acme")
    live = [e for e in got if e["type"] == "store_stats"]
    assert len(live) == 1 and live[0]["scope"] == "tenant" and live[0]["stats"]["chars"] == 10
    assert next(e for e in got if e["type"] == "tool_use")["memory_write"]


def test_prompt_never_routes_tenant_session_log_to_org():
    import prompts

    text = " ".join(prompts.SYSTEM_PROMPT.split())
    assert "user, else tenant, else org" in text
    assert "NEVER write the log line" in text
    assert "else in the org store" not in text


def test_stream_deltas_emit_text_delta_thinking_and_timings():
    events = [
        NS(type="event_start", event=NS(type="agent.thinking", id="th1")),
        NS(type="agent.thinking", id="th1"),
        NS(type="event_start", event=NS(type="agent.message", id="m1")),
        NS(type="event_delta", event_id="m1", delta=NS(type="content_delta", index=0, content=NS(type="text", text="Hel"))),
        NS(type="event_delta", event_id="m1", delta=NS(type="content_delta", index=0, content=NS(type="text", text="lo"))),
        NS(type="agent.message", id="m1", content=[NS(type="text", text="Hello")]),
        NS(type="session.status_idle", stop_reason=NS(type="end_turn")),
    ]
    got = []
    client, result = _run(events, on_event=got.append, stream_deltas=True)
    assert result.answer == "Hello"
    assert [e["text"] for e in got if e["type"] == "text_delta"] == ["Hel", "lo"]
    assert [e["state"] for e in got if e["type"] == "thinking"] == ["start", "end"]
    assert next(e for e in got if e["type"] == "text")["event_id"] == "m1"
    final = got[-1]
    assert {"uploads", "session_created", "first_token", "first_message", "total"} <= set(final["timings"])


FACT = """# t
```fact
id: pol.prod-access.owner@2026-01-01
subject: pol.prod-access.owner
claim: The production access policy is owned by Maya Singh.
source: access-policy.md
authority: policy
effective_from: 2026-01-01
status: active
scope: org
```
"""


def test_prefetch_injects_relevant_facts_at_top_of_turn(monkeypatch):
    monkeypatch.setattr(sr, "fetch_store", lambda client, sid: {"/pol.md": FACT, "/INDEX.md": "x"})
    got = []
    client, _ = _run([NS(type="session.status_idle", stop_reason=NS(type="end_turn"))], prefetch_memory=True, on_event=got.append)
    text = client.sent[0][0]["content"][0]["text"]
    assert "Memory preloaded (as of 2026-12-09)" in text and "pol.prod-access.owner" in text
    assert text.index("Memory preloaded") < text.index("Org memory mount")
    assert "Use the preloaded memory facts" in text
    assert next(e for e in got if e["type"] == "prefetch")["facts"] == 1
    assert "prefetch" in got[-1]["timings"]


def test_prefetch_off_by_default_keeps_original_prompt():
    client, _ = _run([NS(type="session.status_idle", stop_reason=NS(type="end_turn"))])
    text = client.sent[0][0]["content"][0]["text"]
    assert "Memory preloaded" not in text and "Read INDEX.md in each memory mount" in text
