import sys
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from evals import run as cli  # noqa: E402
from evals import spec as sp  # noqa: E402
from evals.harness import RunOutcome  # noqa: E402

from test_evals_harness import GOOD_STORE, ROUND1_STORE, FakeBackend, FakeJudge, run  # noqa: E402


def test_memory_mode_flag_defaults_to_inline():
    assert cli.parse_args(["--scenario", "baseline"]).memory_mode == "inline"
    assert cli.parse_args(["--scenario", "baseline", "--memory-mode", "deferred"]).memory_mode == "deferred"


def test_live_backend_passes_memory_mode_and_reports_timings():
    calls = {}

    def run_session(client, **kw):
        calls.update(kw)
        return NS(session_id="s", answer="A", usage=None, memory_writes=[], tool_events=[], stop_reason="end_turn",
                  errors=[], timings={"answer": 10.0, "memory": 30.0, "total": 41.0}, memory_mode=kw["memory_mode"],
                  memory_summary="2 facts", memory_status="error", memory_error="boom", memory_stop_reason=None)

    backend = cli.LiveBackend(None, budget_cents=50, verbose=False, system_prompt=None, model=None, memory_mode="deferred")
    backend.sr = NS(run_session=run_session)
    session = sp.load_scenario("baseline").sessions[0]
    out = backend.run_session({"agent_id": "a", "environment_id": "e", "stores": {}}, session, None)
    assert calls["memory_mode"] == "deferred"
    assert out.timings["answer"] == 10.0 and out.memory_mode == "deferred" and out.memory_summary == "2 facts"
    assert out.errors == ["memory phase: boom"]


def test_session_record_keeps_timings_and_mode():
    class Timed(FakeBackend):
        def run_session(self, prov, session, today):
            out = super().run_session(prov, session, today)
            out.timings = {"answer": 9.5, "total": 40.0}
            out.memory_mode = "deferred"
            out.memory_summary = "ok"
            return out

    backend = Timed({"s1": "a", "s2": "b"}, {"s1": {"org": ROUND1_STORE}, "s2": {"org": GOOD_STORE}})
    r = run("baseline", backend, FakeJudge())
    s1 = r["sessions"][0]
    assert s1["timings"]["answer"] == 9.5 and s1["memory_mode"] == "deferred" and s1["memory_summary"] == "ok"
