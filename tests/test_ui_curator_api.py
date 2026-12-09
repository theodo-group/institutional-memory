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
                    rejected={"p1": "guard: fact deleted"}, fallback=["p2"])
    g = api.guard_view(r)
    assert g["loss"] == pytest.approx(0.3) and not g["ok"] and g["fallback_used"]
    assert g["violations"] == ["p1: guard: fact deleted"]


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


def test_decide_status_roundtrip():
    client, mem = base.fake_client()
    io = MemoryStoreIO(client, "staging")
    from curator.staging import save_proposals
    p = Proposal(op="add", run_id="r1", phase="light", fact_blocks=[base.TENURE.replace("pol.tenure@2026-01-01", "x.new@2026-01-01").replace("pol.tenure", "x.new")])
    save_proposals(io, [p])
    out = api.decide_status(io, "r1", p.id, "accepted")
    assert out["status"] == "accepted"
    assert io.read_all(prefix="/proposals/r1/")[p.path].count("status: accepted") == 1
    with pytest.raises(ValueError):
        api.decide_status(io, "r1", p.id, "applied")


def test_summaries_view_reads_body():
    p = Proposal(op="summary", run_id="r", phase="rem", subject="policy:prod-access", body="## policy:prod-access\n\nNeeds tenure and pairing.")
    s = api.summaries_view([p])
    assert s[0]["entity"] == "policy:prod-access" and "tenure" in s[0]["theme"]
