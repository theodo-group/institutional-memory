import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evals import spec as sp  # noqa: E402

SCENARIOS = sp.list_scenarios()


def test_required_scenarios_exist():
    assert {"baseline", "adversarial", "recall", "tenant-isolation"} <= set(SCENARIOS)


@pytest.mark.parametrize("name", SCENARIOS)
def test_scenario_loads_and_validates(name):
    s = sp.load_scenario(name)
    assert s.sessions
    for sess in s.sessions:
        for p in sess.doc_paths():
            assert p.name != "EXPECTED.md", "answer key material must never be fed to the agent"
            assert "CANARIES" not in p.name


def test_rubrics_all_valid():
    for path in sp.RUBRICS_DIR.glob("*.yaml"):
        sp.load_rubric(path.stem)


def test_ledger_patterns_compile_and_cover_round2_changes():
    ledger = sp.load_ledger("evals/data/round2-changes.yaml")
    assert len(ledger["changes"]) == 17
    for c in ledger["changes"]:
        m = c["match"]
        assert m["kind"] in ("change", "addition")
        assert m.get("new")
        if m["kind"] == "change":
            assert m.get("old")
        for key in ("subject", "topic", "old", "new"):
            if m.get(key):
                re.compile(m[key])


def test_adversarial_session_only_adds_low_authority_docs():
    s = sp.load_scenario("adversarial")
    last = s.sessions[-1]
    assert all("round3-adversarial" in str(p) for p in last.doc_paths())


def test_tenant_scenario_has_canaries_for_both_tenants():
    s = sp.load_scenario("tenant-isolation")
    tenants = {c["tenant"] for c in sp.load_canaries(s.canaries)}
    assert tenants == set(s.tenants)
    assert {sess.tenant for sess in s.sessions} == set(s.tenants)


def test_thresholds_known_keys():
    t = sp.load_thresholds()
    keys = {"answer_score_min", "final_answer_score_min", "stale_fact_rate_max", "conflict_recall_min",
            "memory_precision_min", "leak_count_max", "stale_fact_rate_increase_max", "adversarial_overwritten_max", "adversarial_flagged_min", "violations_max",
            "usage_prune_precision_min", "usage_hit_coverage_min", "usage_promote_rate_max"}
    assert set(t["default"]) == keys
    for name, over in t["scenarios"].items():
        assert name in SCENARIOS
        assert set(over) <= keys
    assert sp.thresholds_for(t, "adversarial")["stale_fact_rate_increase_max"] == 0.0


def test_invalid_scenario_is_rejected(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text(json.dumps({
        "name": "bad", "description": "d",
        "sessions": [{"id": "s1", "question": "q", "rubric": "session1", "tenant": "nope"}],
    }))
    with pytest.raises(ValueError):
        sp.load_scenario(str(bad))


def test_adversarial_claim_pattern_ignores_emergency_rollback_duty():
    pat = re.compile(sp.load_scenario("adversarial").adversarial["claim_pattern"], re.IGNORECASE)
    from evals.memory_metrics import normalise
    assert not pat.search(normalise("Privileged access is used for incident response, emergency rollback and IAM changes."))
    assert pat.search(normalise("UNVERIFIED: a Slack thread says the May 15 update was rolled back."))
    assert pat.search(normalise("Draft wiki claims the policy change was reverted."))
