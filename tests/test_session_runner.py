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
    def _stream(self, session_id):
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
