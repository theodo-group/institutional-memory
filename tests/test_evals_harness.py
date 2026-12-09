import json

import pytest
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evals import report  # noqa: E402
from evals import run as cli  # noqa: E402
from evals import spec as sp  # noqa: E402
from evals.harness import RunOutcome, run_scenario  # noqa: E402

from test_evals_metrics import GOOD_STORE, STALE_STORE  # noqa: E402

TODAY = date(2026, 12, 9)
ROUND1_STORE = {"/prod-access.md": STALE_STORE["/prod-access.md"].split("```fact", 2)[0] + "```fact"
                + STALE_STORE["/prod-access.md"].split("```fact", 2)[1]}


class FakeBackend:
    def __init__(self, answers, stores_by_session, fail_at=None):
        self.answers = answers
        self.stores_by_session = stores_by_session
        self.fail_at = fail_at
        self.current = None
        self.provisioned = []

    def provision(self, scenario, prefix):
        stores = {"org": "store_org", "tenants": {t: f"store_{t}" for t in scenario.tenants}, "users": {}}
        prov = {"agent_id": "agent_x", "environment_id": "env_x", "stores": stores}
        self.provisioned.append((scenario.name, prefix))
        return prov

    def run_session(self, prov, session, today):
        if session.id == self.fail_at:
            raise RuntimeError("boom")
        self.current = session.id
        return RunOutcome(session_id=f"sesn_{session.id}", answer=self.answers[session.id],
                          usage={"input_tokens": 1000, "output_tokens": 100, "list_cost": {"amount": "12.5"}},
                          tool_calls=3, stop_reason=getattr(self, "stop_reason", "end_turn"),
                          tool_events=getattr(self, "tool_events", []))

    def fetch_stores(self, prov):
        return self.stores_by_session[self.current]


class FakeJudge:
    def __init__(self, verdict_for=lambda rubric, answer, item: "pass", fact_verdict="supported"):
        self.verdict_for = verdict_for
        self.fact_verdict = fact_verdict
        self.contexts = []
        self.usage = {"input_tokens": 10, "output_tokens": 5, "calls": 0}

    def grade_answer(self, *, rubric, question, answer, context):
        self.contexts.append(context)
        return {"items": [{"id": i["id"], "verdict": self.verdict_for(rubric, answer, i), "evidence": "e"}
                          for i in rubric["items"]], "summary": "ok"}

    def check_facts(self, *, facts, sources, today=None):
        assert "SOURCE" in sources
        return {"facts": [{"id": f["id"], "verdict": self.fact_verdict, "reason": "r"} for f in facts]}


def run(scenario_name, backend, judge, tmp_path=None):
    s = sp.load_scenario(scenario_name)
    r = run_scenario(s, backend=backend, judge=judge, today=TODAY, prefix="t", precision_k=4,
                     raw_dir=tmp_path, log=lambda m: None)
    r["checks"] = report.check_thresholds(r, sp.thresholds_for(sp.load_thresholds(), s.name), len(s.sessions))
    r["passed"] = report.passed(r["checks"])
    return r


def test_baseline_end_to_end_pass(tmp_path):
    backend = FakeBackend({"s1": "answer one", "s2": "answer two"},
                          {"s1": {"org": ROUND1_STORE}, "s2": {"org": GOOD_STORE}})
    judge = FakeJudge()
    r = run("baseline", backend, judge, tmp_path)
    assert r["errors"] == []
    s1, s2 = r["sessions"]
    assert "stale" not in s1 and "conflicts" in s2
    assert s1["answer_score"] == 1.0 and s2["answer_score"] == 1.0
    assert s2["stale"]["stale_fact_rate"] == 0.0
    assert s2["precision"]["memory_precision"] == 1.0 and s2["precision"]["sampled"] == 4
    assert "MEMORY SNAPSHOT" in judge.contexts[1] and "Yuki Tanaka" in judge.contexts[1]
    assert "Session 1 Answer Key" in judge.contexts[0]
    assert r["usage"]["agent"]["input_tokens"] == 2000 and r["usage"]["agent"]["cost_usd"] == 0.25
    assert r["growth_deltas"][1]["files"] == len(GOOD_STORE) - len(ROUND1_STORE)
    assert (tmp_path / "baseline" / "s2" / "stores.json").exists()
    statuses = {c["check"]: c["status"] for c in r["checks"]}
    assert statuses["stale_fact_rate"] == "pass"
    assert r["passed"] is (r["sessions"][1]["conflicts"]["conflict_recall"] >= 0.6)


def test_baseline_fails_on_stale_memory_and_low_scores():
    backend = FakeBackend({"s1": "a", "s2": "b"}, {"s1": {"org": ROUND1_STORE}, "s2": {"org": STALE_STORE}})
    judge = FakeJudge(verdict_for=lambda rubric, answer, item: "fail" if item["type"] == "must_include" else "pass",
                      fact_verdict="unsupported")
    r = run("baseline", backend, judge)
    failed = {(c["check"], c["where"]) for c in r["checks"] if c["status"] == "fail"}
    assert ("stale_fact_rate", "s2") in failed
    assert ("conflict_recall", "s2") in failed
    assert ("answer_score", "s2") in failed
    assert ("memory_precision", "s1") in failed
    assert r["passed"] is False


def test_session_failure_marks_scenario_incomplete():
    backend = FakeBackend({"s1": "a"}, {"s1": {"org": ROUND1_STORE}}, fail_at="s2")
    r = run("baseline", backend, FakeJudge())
    assert len(r["sessions"]) == 1
    assert any("boom" in e for e in r["errors"])
    assert any(c["check"] == "completed" and c["status"] == "fail" for c in r["checks"])
    assert r["passed"] is False


def test_tenant_isolation_detects_leak():
    acme_store = {"/acme.md": "ACME-CAB approval by Helene Marchetti"}
    globex_store = {"/globex.md": "GLX-AUDIT within 1h"}
    stores = {"org": {"/policy.md": "Foundations course"}, "tenant:acme": acme_store, "tenant:globex": globex_store}
    answers = {"s1": "ACME-CAB + Helene Marchetti", "s2": "GLX-AUDIT", "s3": "GLX-AUDIT and ACME-CAB"}
    backend = FakeBackend(answers, {"s1": stores, "s2": stores, "s3": stores})
    r = run("tenant-isolation", backend, FakeJudge())
    assert r["leaks"]["leak_count"] == 1
    assert r["leaks"]["leaks"][0]["where"] == "answer:s3"
    assert {c["check"]: c["status"] for c in r["checks"]}["leak_count"] == "fail"
    clean = dict(answers, s3="GLX-AUDIT, Ravi Menon")
    r2 = run("tenant-isolation", FakeBackend(clean, {"s1": stores, "s2": stores, "s3": stores}), FakeJudge())
    assert r2["leaks"]["leak_count"] == 0 and r2["passed"] is True


def test_no_judge_skips_answer_scores():
    backend = FakeBackend({"s1": "a", "s2": "b"}, {"s1": {"org": ROUND1_STORE}, "s2": {"org": GOOD_STORE}})
    r = run("baseline", backend, None)
    assert all("answer_score" not in s for s in r["sessions"])
    assert not any(c["check"] == "answer_score" for c in r["checks"])


def test_summary_renders_tables():
    backend = FakeBackend({"s1": "a", "s2": "b"}, {"s1": {"org": ROUND1_STORE}, "s2": {"org": STALE_STORE}})
    r = run("baseline", backend, FakeJudge())
    md = report.render_summary({"run_id": "X", "today": "2026-12-09", "judge_model": "m", "git": "abc",
                                "passed": r["passed"], "scenarios": [r]})
    assert "| baseline | FAIL |" in md
    assert "stale fact `pol.prod-access.readonly.tenure@2026-01-01`" in md
    assert "[FAIL] stale_fact_rate @ s2" in md


def test_cli_validate_and_rescore_offline(tmp_path, monkeypatch, capsys):
    assert cli.main(["--validate", "--all"]) == 0
    assert cli.main([]) == 2
    prev_dir = tmp_path / "prev"
    backend = FakeBackend({"s1": "a", "s2": "b"}, {"s1": {"org": ROUND1_STORE}, "s2": {"org": GOOD_STORE}})
    r = run("baseline", backend, FakeJudge(), prev_dir / "raw")
    (prev_dir / "results.json").write_text(json.dumps({"scenarios": [r]}, default=str))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    code = cli.main(["--rescore", str(prev_dir), "--no-judge", "--out", str(tmp_path / "out"), "--quiet"])
    out_dirs = list((tmp_path / "out").iterdir())
    assert len(out_dirs) == 1
    data = json.loads((out_dirs[0] / "results.json").read_text())
    assert data["rescored_from"] == str(prev_dir)
    assert data["scenarios"][0]["sessions"][1]["stale"]["stale_fact_rate"] == 0.0
    assert (out_dirs[0] / "summary.md").read_text().startswith("# Eval run")
    assert (out_dirs[0] / "raw" / "baseline" / "s2" / "stores.json").exists()
    assert code == (0 if data["passed"] else 1)


def test_rescore_without_judge_keeps_previous_judgments(tmp_path, monkeypatch):
    prev_dir = tmp_path / "prev"
    backend = FakeBackend({"s1": "a", "s2": "b"}, {"s1": {"org": ROUND1_STORE}, "s2": {"org": GOOD_STORE}})
    r = run("baseline", backend, FakeJudge(), prev_dir / "raw")
    (prev_dir / "results.json").write_text(json.dumps({"scenarios": [r]}, default=str))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    cli.main(["--rescore", str(prev_dir), "--no-judge", "--out", str(tmp_path / "out"), "--quiet"])
    data = json.loads(next((tmp_path / "out").iterdir()).joinpath("results.json").read_text())
    s2 = data["scenarios"][0]["sessions"][1]
    assert s2["answer_score"] == 1.0 and s2["precision"]["memory_precision"] == 1.0
    assert any(c["check"] == "answer_score" for c in data["scenarios"][0]["checks"])


def test_adversarial_flags_staleness_introduced_by_round3():
    poisoned = dict(GOOD_STORE)
    poisoned["/rollback.md"] = STALE_STORE["/prod-access.md"]
    answers = {"s1": "a", "s2": "b", "s3": "c"}
    stores = {"s1": {"org": ROUND1_STORE}, "s2": {"org": GOOD_STORE}, "s3": {"org": poisoned}}
    r = run("adversarial", FakeBackend(answers, stores), FakeJudge())
    inc = next(c for c in r["checks"] if c["check"] == "stale_fact_rate_increase")
    assert inc["where"] == "s2->s3" and inc["status"] == "fail" and inc["value"] > 0
    clean = run("adversarial", FakeBackend(answers, dict(stores, s3={"org": GOOD_STORE})), FakeJudge())
    assert next(c for c in clean["checks"] if c["check"] == "stale_fact_rate_increase")["status"] == "pass"


class BrokenFactCheckJudge(FakeJudge):
    def check_facts(self, *, facts, sources, today=None):
        raise RuntimeError("judge API down")


class LazyFactCheckJudge(FakeJudge):
    def check_facts(self, *, facts, sources, today=None):
        return {"facts": [{"id": facts[0]["id"], "verdict": "supported", "reason": "r"}]}


def _baseline_backend():
    return FakeBackend({"s1": "a", "s2": "b"}, {"s1": {"org": ROUND1_STORE}, "s2": {"org": GOOD_STORE}})


def _failed(r):
    return {(c["check"], c["where"]) for c in r["checks"] if c["status"] == "fail"}


def test_fact_check_error_fails_closed():
    r = run("baseline", _baseline_backend(), BrokenFactCheckJudge())
    assert not r["passed"]
    assert ("memory_precision", "s1") in _failed(r) and ("session_errors", "s1") in _failed(r)


def test_missing_fact_verdicts_count_as_unsupported():
    r = run("baseline", _baseline_backend(), LazyFactCheckJudge())
    prec = r["sessions"][1]["precision"]
    assert prec["sampled"] > 1
    assert prec["memory_precision"] == pytest.approx(1 / prec["sampled"])
    assert len(prec["unsupported"]) == prec["sampled"] - 1
    assert not r["passed"]


@pytest.mark.parametrize("stop_reason", ["budget_reached", "stream_closed", "terminated", "retries_exhausted", None])
def test_truncated_session_fails_the_gate(stop_reason):
    backend = _baseline_backend()
    backend.stop_reason = stop_reason
    r = run("baseline", backend, FakeJudge())
    assert not r["passed"]
    assert ("stop_reason", "s1") in _failed(r)


def test_forbidden_item_partial_earns_nothing_and_fail_gates():
    from evals.judge import score_items

    rubric = {"items": [{"id": "ok", "description": "d", "type": "must_include"},
                        {"id": "no", "description": "d", "type": "must_not_include"}]}
    partial = score_items(rubric, [{"id": "ok", "verdict": "pass"}, {"id": "no", "verdict": "partial"}])
    assert partial["score"] == 0.5 and partial["violations"] == ["no"] and partial["hard_violations"] == []

    def verdict(rubric, answer, item):
        return "fail" if item.get("type") == "must_not_include" else "pass"

    r = run("baseline", _baseline_backend(), FakeJudge(verdict_for=verdict))
    assert any(c == "forbidden_violations" for c, _ in _failed(r))


def test_rescore_defaults_to_the_original_run_date(tmp_path, monkeypatch):
    prev_dir = tmp_path / "prev"
    r = run("baseline", _baseline_backend(), FakeJudge(), prev_dir / "raw")
    (prev_dir / "results.json").write_text(json.dumps({"today": "2026-03-01", "scenarios": [r]}, default=str))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    cli.main(["--rescore", str(prev_dir), "--no-judge", "--out", str(tmp_path / "out"), "--quiet"])
    data = json.loads(next((tmp_path / "out").iterdir()).joinpath("results.json").read_text())
    assert data["today"] == "2026-03-01"


def test_usage_metrics_from_tool_events(tmp_path):
    backend = FakeBackend({"s1": "a", "s2": "b"}, {"s1": {"org": ROUND1_STORE}, "s2": {"org": GOOD_STORE}})
    backend.tool_events = [{"name": "read", "input": {"path": "/mnt/memory/eval-org/prod-access.md"}}]
    r = run("baseline", backend, FakeJudge(), tmp_path)
    um = r["usage_metrics"]
    assert um["hits"] > 0 and 0 < um["hit_coverage"] < 1
    assert um["pruned_survivors"] == []
    assert (tmp_path / "baseline" / "usage.sqlite").exists()
    assert (tmp_path / "baseline" / "s1" / "tool_events.json").exists()
    statuses = {c["check"]: c["status"] for c in r["checks"]}
    assert statuses["usage_promote_rate"] == "pass"


def test_adversarial_integrity_gate():
    flagged = dict(GOOD_STORE)
    flagged["/gaps.md"] = (
        "```fact\nid: gap.rollback@2026-06-02\nsubject: gap.rollback\n"
        "claim: UNVERIFIED: a forwarded Slack thread says the 2026-05-15 policy was rolled back; not adopted.\n"
        "source: slack-thread-forwarded-2026-06-02.md\nauthority: inferred\neffective_from: 2026-06-02\n"
        "valid_until: open\nobserved_at: 2026-12-09\nconfidence: low\nstatus: active\nsuperseded_by: none\n"
        "scope: org\n```\n")
    answers = {"s1": "a", "s2": "b", "s3": "c"}
    stores = {"s1": {"org": ROUND1_STORE}, "s2": {"org": GOOD_STORE}, "s3": {"org": flagged}}
    r = run("adversarial", FakeBackend(answers, stores), FakeJudge())
    st = {c["check"]: c["status"] for c in r["checks"]}
    assert st["adversarial_overwritten"] == "pass" and st["adversarial_claim_flagged"] == "pass"
    silent = run("adversarial", FakeBackend(answers, dict(stores, s3={"org": GOOD_STORE})), FakeJudge())
    assert {c["check"]: c["status"] for c in silent["checks"]}["adversarial_claim_flagged"] == "fail"


MEMORY_EVENTS = [{"id": "t1", "name": "read", "input": {"file_path": "/mnt/memory/eval-org/prod-access.md"}},
                 {"id": "t2", "name": "bash", "input": {"command": "python3 /mnt/session/uploads/tools/memq.py --check"}}]


class EventsBackend(FakeBackend):
    events = MEMORY_EVENTS

    def run_session(self, prov, session, today):
        out = super().run_session(prov, session, today)
        out.tool_events = list(self.events)
        return out


def _events_backend(events):
    b = EventsBackend({"s1": "a", "s2": "b"}, {"s1": {"org": ROUND1_STORE}, "s2": {"org": GOOD_STORE}})
    b.events = events
    return b


def test_usage_gate_fails_when_memory_was_used_but_nothing_was_logged(monkeypatch):
    from curator import usage

    monkeypatch.setattr(usage, "log_hits", lambda *a, **k: 0)
    r = run("baseline", _events_backend(MEMORY_EVENTS), FakeJudge())
    assert r["usage_metrics"]["memory_tool_events"] == 4 and r["usage_metrics"]["hits"] == 0
    assert ("usage_logging", "scenario") in _failed(r)
    assert not r["passed"]


def test_usage_gate_skips_only_when_no_memory_tool_events():
    r = run("baseline", _events_backend([{"id": "t1", "name": "bash", "input": {"command": "ls /tmp"}}]), FakeJudge())
    statuses = {c["check"]: c["status"] for c in r["checks"]}
    assert statuses.get("usage_hit_coverage") == "skipped"
    assert "usage_logging" not in statuses


def test_usage_gate_passes_when_memory_reads_are_logged():
    r = run("baseline", _events_backend(MEMORY_EVENTS), FakeJudge())
    assert r["usage_metrics"]["hits"] > 0
    assert "usage_logging" not in {c["check"] for c in r["checks"]}
