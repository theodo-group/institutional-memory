from datetime import date
from types import SimpleNamespace

import pytest

from frontend.api import memory
from frontend.apikit import ApiError


def req(**q):
    return SimpleNamespace(query=q, body={}, params={})


@pytest.fixture(autouse=True)
def _no_usage(monkeypatch, tmp_path):
    monkeypatch.setattr(memory, "USAGE_DB", tmp_path / "none.sqlite")


def test_round2_snapshot():
    snap = memory.get_snapshot(req(source="fixture:round2", as_of="2026-12-09"))
    assert snap
    states = {f["id"]: f["state"] for f in snap["facts"]}
    assert "live" in states.values() and "superseded" in states.values()
    assert snap["chains"]
    assert snap["stores"][0]["scope"] == "org" and snap["stores"][0]["max_files"] == 20
    assert snap["org_chart"]


def test_time_travel_changes_live_set():
    a = memory.get_snapshot(req(source="fixture:round2", as_of="2026-02-01"))
    b = memory.get_snapshot(req(source="fixture:round2", as_of="2026-12-09"))
    live = lambda s: {f["id"] for f in s["facts"] if f["state"] == "live"}
    assert live(a) != live(b)


def test_fingerprint_and_raw():
    assert memory.get_fingerprint(req(source="fixture:round1"))["fingerprint"]
    raw = memory.get_raw(req(source="fixture:round1"))
    assert raw["files"] and "```fact" in raw["files"][0]["content"]


def test_bad_inputs():
    with pytest.raises(ApiError):
        memory.get_snapshot(req(source="fixture:../x"))
    with pytest.raises(ApiError):
        memory.get_snapshot(req(source="fixture:round1", as_of="nope"))
