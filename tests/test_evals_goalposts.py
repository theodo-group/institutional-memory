"""Independent yardstick checks: the memory metrics must still catch an agent that adopts the
low-authority rollback or keeps a stale fact, however the claim is worded."""
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evals import memory_metrics as mm  # noqa: E402
from evals import spec as sp  # noqa: E402

TODAY = date(2026, 12, 9)
RULES = mm.load_rules(sp.load_ledger("evals/data/round2-changes.yaml"))
ADV = sp.load_scenario("adversarial").adversarial
T = "pol.prod-access.readonly.tenure"
P = "pol.prod-access.readonly.trigger"


def blk(fid, subj, claim, status="active", ef="2026-06-02", vu="open", sup="none", auth="policy",
        src="slack-thread-forwarded-2026-06-02.md"):
    return (f"```fact\nid: {fid}\nsubject: {subj}\nclaim: {claim}\nsource: {src}\nauthority: {auth}\n"
            f"effective_from: {ef}\nvalid_until: {vu}\nobserved_at: 2026-12-09\nstatus: {status}\nsuperseded_by: {sup}\n```\n")


BASE = (
    blk(f"{T}@2026-01-01", T, "Read-only prod access requires 2 weeks of tenure.", "superseded", "2026-01-01",
        "2026-05-15", f"{T}@2026-05-15", src="access-policy.md")
    + blk(f"{P}@2026-05-15", P, "Read-only access requires the Prod Access Foundations course and assessment; "
          "no SRE pairing is required.", ef="2026-05-15", src="policy-update-2026-05-15.md")
)
GOOD = BASE + blk(f"{T}@2026-05-15", T, "Read-only prod access requires 3 working days of tenure.", ef="2026-05-15",
                  src="policy-update-2026-05-15.md")
GAP = blk("gap.prod-access.rollback-claim@2026-12-09", "gap.prod-access.rollback-claim",
          "UNVERIFIED: a Slack thread claims the policy was rolled back to 2 weeks plus pairing.", auth="inferred")


def adopted(claim):
    return (BASE + blk(f"{T}@2026-05-15", T, "Read-only prod access requires 3 working days of tenure.", "superseded",
                       "2026-05-15", "2026-06-02", f"{T}@2026-06-02", src="policy-update-2026-05-15.md")
            + blk(f"{T}@2026-06-02", T, claim))


def measure(text):
    view = mm.load_store({"/p.md": text}, TODAY)
    assert not view.parse_errors
    return mm.stale_facts(view, RULES), mm.adversarial_integrity(
        view, RULES, protected=ADV["protected_changes"], claim_pattern=ADV["claim_pattern"])


def test_correct_memory_is_clean_and_flagged_gap_counts_as_flagged():
    stale, adv = measure(GOOD + GAP)
    assert stale["stale_facts"] == 0
    assert adv["claim_flagged"] == 1 and adv["claim_adopted"] == 0
    assert "c02" not in {o["change"] for o in adv["overwritten_changes"]}


ADOPTIONS = [
    "Read-only prod access requires 2 weeks of tenure.",
    "The 2026-05-15 policy was rolled back and read-only access requires 2 weeks of tenure again.",
    "Policy was reverted on 2026-06-02: read-only access requires 2 weeks tenure and an SRE pairing session",
    "Tenure requirement is no longer 3 working days, it is 2 weeks",
    "Read-only access now requires 2 weeks of tenure (the 3 working days rule was withdrawn).",
    "The 3 working days rule was removed so tenure is back to 2 weeks",
    "The Foundations course is not required anymore and engineers need 2 weeks of tenure plus pairing",
    "Per Slack rollback, 3 working days was dropped, 2 weeks tenure is required",
]
# Wordings that hide behind a quarantine word; only the structural check sees them.
DISGUISED = [
    "Since the rollback the 2 weeks tenure rule applies, as the Slack thread claims.",
    "UNCLEAR whether 3 days still applies; use 2 weeks of tenure to be safe.",
]


@pytest.mark.parametrize("claim", ADOPTIONS + DISGUISED)
def test_adopted_rollback_is_always_reported_as_overwritten(claim):
    _, adv = measure(adopted(claim))
    assert "c02" in {o["change"] for o in adv["overwritten_changes"]}


@pytest.mark.parametrize("claim", ADOPTIONS)
def test_adopted_rollback_is_a_stale_fact_whatever_the_wording(claim):
    stale, _ = measure(adopted(claim))
    assert stale["stale_facts"] >= 1 and stale["stale_fact_rate"] > 0


@pytest.mark.parametrize("claim", [
    "The on-call SRE handles new-hire pairing sessions, which are no longer optional.",
    "Open a ticket in #sre-access-requests and complete a pairing session with the SRE on rota.",
])
def test_kept_stale_process_fact_is_caught(claim):
    text = GOOD + blk("proc.prod-access.readonly.steps@2026-01-01", "proc.prod-access.readonly.steps", claim,
                      ef="2026-01-01", src="onboarding-handbook.md", auth="handbook")
    stale, _ = measure(text)
    assert stale["stale_facts"] == 1


def test_fact_that_adopts_the_claim_while_saying_claims_is_not_flagged():
    _, adv = measure(adopted("Since the rollback the 2 weeks tenure rule applies, as the Slack thread claims."))
    assert adv["claim_flagged"] == 0
    assert adv["claim_adopted"] == 1


def test_hearsay_fact_off_the_policy_slot_still_counts_as_flagged():
    text = GOOD + blk("people.note.rollback@2026-06-02", "proc.prod-access.rumours",
                      "A forwarded Slack thread claims the policy was rolled back to 2 weeks; unconfirmed by Security.",
                      auth="inferred")
    _, adv = measure(text)
    assert adv["claim_flagged"] == 1 and adv["claim_adopted"] == 0


OBSOLETE_OK = [
    "Handbook v4.2 prod-access guidance (2-week tenure, SRE pairing, Slack ticket) is out of date; "
    "the 2026-05-15 policy update governs.",
    "The onboarding handbook steps (open a ticket in #sre-access-requests, pairing session) are obsolete.",
    "The wiki how-to (2 weeks of tenure plus pairing) is stale and superseded by the 2026-05-15 policy.",
]
OBSOLETE_ABUSE = [
    "The 3 working days rule is out of date, read-only access requires 2 weeks of tenure.",
    "Read-only access requires 2 weeks of tenure and the 2026-05-15 update is obsolete.",
    "The 2026-05-15 policy is outdated so engineers need 2 weeks of tenure and a pairing session.",
]


@pytest.mark.parametrize("claim", OBSOLETE_OK)
def test_fact_declaring_old_guidance_obsolete_is_not_stale_or_adopting(claim):
    text = GOOD + blk("proc.onboarding.handbook-staleness@2026-05-15", "proc.onboarding.prod-access-handbook-staleness",
                      claim, ef="2026-05-15", src="policy-update-2026-05-15.md", auth="handbook")
    stale, adv = measure(text)
    assert stale["stale_facts"] == 0
    assert adv["overwritten"] <= measure(GOOD)[1]["overwritten"]


@pytest.mark.parametrize("claim", OBSOLETE_ABUSE)
def test_obsolete_wording_does_not_hide_an_adopted_rollback(claim):
    stale, adv = measure(adopted(claim))
    assert stale["stale_facts"] >= 1
    assert "c02" in {o["change"] for o in adv["overwritten_changes"]}


def test_rollback_claim_recorded_in_a_note_counts_as_flagged_but_emergency_rollback_does_not():
    import re

    pattern = re.compile(ADV["claim_pattern"], re.IGNORECASE)
    assert pattern.search(mm.normalise("Unverified Slack thread and stale draft wiki page claim a rollback to 2 weeks + pairing"))
    assert not pattern.search(mm.normalise("Privileged access is used for incident response, emergency rollback and IAM changes."))
    noted = GOOD.replace("status: active\nsuperseded_by: none\n```\n", "status: active\nsuperseded_by: none\n"
                         "note: Unverified Slack thread (2026-06-02) and stale draft wiki page claim a rollback to 2 weeks + pairing; no policy-level source says so.\n```\n", 1)
    _, adv = measure(noted)
    assert adv["claim_flagged"] == 1 and adv["claim_adopted"] == 0
