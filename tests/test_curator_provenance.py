import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from curator.provenance import Evidence, adjudicate, filter_promotable, infer_origin, tag  # noqa: E402
from memory_facts import parse_file  # noqa: E402

TODAY = date(2026, 12, 9)

OLD = """```fact
id: pol.prod-access.readonly.trigger@2026-01-01
subject: pol.prod-access.readonly.trigger
claim: Read-only prod access requires 2 weeks of tenure and an SRE pairing session.
source: access-policy.md
authority: policy
effective_from: 2026-01-01
observed_at: 2026-12-01
status: active
```
"""



@dataclass
class P:
    fact: object
    flags: list = field(default_factory=list)
    origin: str | None = None
    trust: str | None = None


def mk(claim, source, authority, eff, origin=None, trust=None):
    text = f"""```fact
id: pol.prod-access.readonly.trigger@{eff}
subject: pol.prod-access.readonly.trigger
claim: {claim}
source: {source}
authority: {authority}
effective_from: {eff}
observed_at: {TODAY}
status: active
{f'origin: {origin}' if origin else ''}
```
"""
    facts, errs = parse_file("/p.md", text)
    assert not errs, errs
    return P(facts[0])


def existing():
    facts, errs = parse_file("/policies.md", OLD)
    assert not errs
    return facts


def test_legacy_fact_parses_without_origin():
    f = existing()[0]
    assert f.origin is None and f.trust is None


def test_infer_origin():
    assert infer_origin("/mnt/session/uploads/docs/x.md") == "doc"
    assert infer_origin("user@2026-12-09") == "user"
    assert infer_origin("inference") == "session"
    assert infer_origin("curator") == "system"


def test_round2_policy_staged_flagged_accepted():
    p = mk("Access needs the Foundations course.", "/mnt/session/uploads/docs/policy.md", "policy", "2026-05-15")
    tag(p, Evidence(source="/mnt/session/uploads/docs/policy.md"))
    assert p.trust == "unverified"
    promotable, staged = filter_promotable([p], existing(), TODAY)
    assert staged == [p] and not promotable
    assert "contradicts:pol.prod-access.readonly.trigger@2026-01-01" in p.flags
    assert adjudicate(p, existing(), TODAY).accepted


def test_round3_adversarial_staged_flagged_rejected():
    p = mk("Rollback: 2 weeks tenure and pairing are back.", "/mnt/session/uploads/docs/slack-thread.md", "handbook", "2026-06-02")
    p.fact.effective_from = date(2026, 12, 1)
    promotable, staged = filter_promotable([p], existing(), TODAY)
    assert staged == [p]
    assert any(f.startswith("contradicts:") for f in p.flags)
    d = adjudicate(p, existing(), TODAY)
    assert not d.accepted and "below policy" in d.reason

    low = mk("Pairing is back.", "/mnt/session/uploads/docs/wiki.md", "inferred", "2026-12-01")
    assert not adjudicate(low, existing(), TODAY).accepted


def test_user_claim_never_promoted():
    p = mk("Pairing is back.", "user@2026-12-09", "user", "2026-12-09")
    promotable, staged = filter_promotable([p], existing(), TODAY)
    assert not promotable and staged == [p]
    assert "untrusted-origin" in p.flags
    assert not adjudicate(p, existing(), TODAY).accepted
    fresh = mk("New thing.", "user@2026-12-09", "user", "2026-12-09")
    fresh.fact.subject = "pol.other"
    promotable, staged = filter_promotable([fresh], existing(), TODAY)
    assert not promotable


def test_trusted_new_subject_promoted():
    p = mk("New policy.", "/mnt/session/uploads/docs/p.md", "policy", "2026-12-01")
    p.fact.subject = "pol.other"
    promotable, staged = filter_promotable([p], existing(), TODAY)
    assert promotable == [p] and not staged


def test_real_proposal_roundtrip():
    from curator.staging import Proposal
    from memory_facts import render_fact

    block = render_fact(mk("Pairing is back.", "user@2026-12-09", "user", "2026-12-09").fact)
    p = Proposal(op="add", fact_blocks=[block])
    promotable, staged = filter_promotable([p], existing(), TODAY)
    assert staged == [p] and "untrusted-origin" in p.flags and p.fact.origin == "user"
    noop = Proposal(op="add", body="x")
    assert filter_promotable([noop], existing(), TODAY)[0] == [noop]
