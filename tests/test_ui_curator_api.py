import json
from types import SimpleNamespace

import pytest

from frontend.api import curator as api
from frontend.api import curator_fixture as fx
from curator.staging import ApplyReport, Proposal, MemoryStoreIO

import tests.test_curator_phases as base


def req(query=None, body=None):
    return SimpleNamespace(query=query or {}, body=body or {})


def test_args_merges_query_and_body_and_unwraps_lists():
    a = api.args(req({"source": ["fixture"]}, {"dry_run": False}))
    assert a == {"source": "fixture", "dry_run": False}


def test_fixture_bundle_has_every_op_and_status():
    b = api.get_fixture(req())
    assert {p["op"] for p in b["proposals"]} == {"add", "supersede", "retract", "merge", "summary", "promote", "prune"}
    assert {p["status"] for p in b["proposals"]} == {"staged", "accepted", "rejected", "applied"}
    assert b["guard"]["fallback_used"] and b["guard"]["violations"]


def test_fixture_run_streams_phases_in_order():
    events = list(api.run(req(body={"source": "fixture", "delay": 0})))
    phases = [(e["phase"], e["state"]) for e in events if e["type"] == "phase"]
    assert phases == [("light", "running"), ("light", "done"), ("rem", "running"), ("rem", "done"),
                      ("deep", "running"), ("deep", "blocked")]
    assert events[0]["type"] == "start" and events[-1]["type"] == "done"
    assert events[-1]["applied"] == 0


def test_guard_view_computes_loss_and_violations():
    r = ApplyReport(run_id="r", scope="org", target_store_id="t", facts_before=10, facts_after=7,
                    rejected={"p1": "guard: fact deleted"}, fallback=["p2"],
                    verdicts={"p1": {"guard_ok": False, "violations": ["guard: fact deleted"], "loss_ratio": 0.3, "outcome": "rejected"},
                              "p2": {"guard_ok": False, "violations": ["x"], "loss_ratio": 0.0, "outcome": "accepted-fallback"}})
    g = api.guard_view(r)
    assert g["loss"] == pytest.approx(0.3) and not g["ok"] and g["fallback_used"]
    assert "p1: guard: fact deleted" in g["violations"] and g["verdicts"]["p2"]["outcome"] == "accepted-fallback"


def test_snapshot_listing_and_restore_path_guard(tmp_path):
    d = tmp_path / "store1"
    d.mkdir()
    (d / "a.json").write_text(json.dumps({"store_id": "store1", "label": "x", "created_at": "2026-01-01", "files": {"/a.md": "x"}}))
    (d / "junk.json").write_text("nope")
    got = api.list_snapshots("store1", root=tmp_path)
    assert len(got) == 1 and got[0]["files"] == 1
    with pytest.raises(ValueError):
        api._safe_snapshot("../../etc/passwd")


def test_fixture_restore_returns_plan():
    r = api.post_restore(req(body={"source": "fixture"}))
    assert set(r["plan"]) == {"create", "update", "delete"} and r["dry_run"] and not r["applied"]


def test_usage_view_insufficient_data(tmp_path):
    from curator import usage

    conn = usage.connect(":memory:")
    v = api.usage_view(base.base_store(), conn)
    assert not v["ready"] and v["observation"]["min_sessions"] == 5 and v["observation"]["min_days"] == 14
    assert v["candidates"] == []


def test_decide_is_client_side_and_validates_status():
    assert api.post_decide(req(body={"proposal_id": "x", "status": "accepted"}))["status"] == "accepted"
    with pytest.raises(ValueError):
        api.post_decide(req(body={"proposal_id": "x", "status": "applied"}))


def test_live_run_goes_through_run_curator_with_real_guard(monkeypatch):
    client, mem = base.fake_client(base.base_store())
    monkeypatch.setattr(api, "client", lambda: client)
    monkeypatch.setattr(api, "load_stores", lambda: None)
    import curator.run as run_mod
    monkeypatch.setattr(run_mod, "resolve_target_store", lambda c, p, s, st=None: "target")
    monkeypatch.setattr(run_mod, "ensure_staging_store", lambda c, p, s: "staging")
    events = list(api.live_run({"prefix": "t", "dry_run": True, "use_llm": False}))
    kinds = [e["type"] for e in events]
    assert kinds[0] == "start" and kinds[-1] == "done" and "guard" in kinds
    assert [(e["phase"], e["state"]) for e in events if e["type"] == "phase"][:4] == [
        ("light", "running"), ("light", "done"), ("rem", "running"), ("rem", "done")]
    g = next(e for e in events if e["type"] == "guard")["guard"]
    assert g["ok"] and g["lost"] == 0 and g["max_loss"] == 0.25
    assert not [c for c in mem.calls if c[1] == "target"]


def test_config_default_source(monkeypatch):
    monkeypatch.setattr(api, "has_live_stores", lambda: False)
    assert api.get_config(req())["default_source"] == "fixture"


def test_summaries_view_reads_body():
    p = Proposal(op="summary", run_id="r", phase="rem", subject="policy:prod-access", body="## policy:prod-access\n\nNeeds tenure and pairing.")
    s = api.summaries_view([p])
    assert s[0]["entity"] == "policy:prod-access" and "tenure" in s[0]["theme"]


def test_blank_prefix_falls_back_to_stores_file(monkeypatch):
    monkeypatch.setattr(api, "load_stores", lambda: {"org": "store_org", "tenants": {"acme": "store_acme"}, "users": {}})
    assert api.target_for(None, {"scope": "org"}) == "store_org"
    assert api.target_for(None, {"scope": "tenant:acme"}) == "store_acme"


def test_get_proposals_never_creates_a_staging_store(monkeypatch):
    created = []
    stores = SimpleNamespace(list=lambda limit=100: [], create=lambda **kw: created.append(kw))
    c = SimpleNamespace(beta=SimpleNamespace(memory_stores=stores))
    monkeypatch.setattr(api, "client", lambda: c)
    monkeypatch.setattr(api, "load_stores", lambda: None)
    out = api.get_proposals(req({"prefix": "uicur", "run_id": "r1"}))
    assert out == {"proposals": []} and created == []
