import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from curator import usage  # noqa: E402

NOW = datetime(2026, 12, 9, tzinfo=timezone.utc)
STORE = {"policy.md": (
    "```fact\nid: a.tenure\nsubject: a.tenure\nclaim: 3 days\nstatus: active\nauthority: handbook\n```\n")}


def fact(id, subject, status="active", authority="handbook", conflict=None):
    return SimpleNamespace(id=id, subject=subject, status=status, authority=authority, confidence="high",
                           scope="org", effective_from=None, valid_until=None, conflict_with=conflict)


def run(db, sid, events, days_ago, q="q"):
    r = SimpleNamespace(session_id=sid, tool_events=events)
    return usage.log_hits(r, question=q, db=db, store_files=STORE, now=NOW - timedelta(days=days_ago))


def test_extract_memq_and_read():
    hits = usage.extract_hits(
        [{"name": "bash", "input": {"command": "python memq.py \"select * from facts where subject='a.tenure'\""}},
         {"name": "read", "input": {"path": "/mnt/memory/org/policy.md"}}], STORE)
    assert any(h["kind"] == "query" and h["subject"] == "a.tenure" for h in hits)
    assert any(h["kind"] == "read" and h["store"] == "org" for h in hits)


def test_log_nonfatal():
    assert usage.log_hits(SimpleNamespace(), db=":memory:") == 0


def test_proposals(tmp_path):
    db = tmp_path / "u.sqlite"
    for i in range(6):
        run(db, f"s{i}", [{"name": "bash", "input": {"command": "memq.py select a.tenure"}}], 40 - i, q=f"q{i % 3}")
    conn = usage.connect(db)
    facts = [fact("a.tenure", "a.tenure"), fact("a.old", "a.old", "superseded", "inferred"),
             fact("p.x", "p.x", "superseded", "policy"), fact("only", "only", authority="inferred")]
    props = usage.usage_proposals(facts, conn, now=NOW)
    ops = {(p.op, p.fact_id) for p in props}
    assert ("prune", "a.old") in ops
    assert ("prune", "p.x") not in ops
    assert ("prune", "only") not in ops
    assert ("prune", "a.tenure") not in ops


def test_min_window_blocks(tmp_path):
    db = tmp_path / "u.sqlite"
    run(db, "s0", [], 1)
    conn = usage.connect(db)
    assert usage.usage_proposals([fact("a.old", "a.old", "superseded", "inferred")], conn, now=NOW) == []


def test_usage_metrics():
    from evals import memory_metrics as mm
    P = usage.Proposal
    m = mm.usage_metrics([P(op="prune", fact_id="a", subject="s1"), P(op="prune", fact_id="b", subject="s2"),
                          P(op="promote", fact_id="c", subject="s3")], {"s1"}, 10, {"s1", "s2"}, {"s1", "s2", "s3", "s4"})
    assert m["prune_precision"] == 0.5 and m["pruned_survivors"] == ["a"]
    assert m["hit_coverage"] == 0.5 and m["promote_rate"] == 0.1
