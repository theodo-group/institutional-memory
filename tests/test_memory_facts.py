import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from memory_facts import (  # noqa: E402
    Fact,
    active_facts,
    current,
    explain_history,
    history,
    is_valid_at,
    parse_file,
    parse_store,
    render_fact,
    stale_facts,
    supersede,
    validate,
)

TODAY = date(2026, 12, 9)


def block(**kw) -> str:
    defaults = {
        "id": None,
        "subject": None,
        "claim": "x",
        "source": "access-policy.md",
        "authority": "policy",
        "effective_from": "2026-01-01",
        "valid_until": "open",
        "observed_at": "2026-12-09",
        "confidence": "high",
        "status": "active",
        "superseded_by": "none",
        "scope": "org",
    }
    defaults.update(kw)
    if defaults["id"] is None:
        defaults["id"] = f"{defaults['subject']}@{defaults['effective_from']}"
    body = "\n".join(f"{k}: {v}" for k, v in defaults.items() if v is not None)
    return f"```fact\n{body}\n```\n"


ROUND1_PROD_ACCESS = (
    "# Prod access\n\nSome prose that the parser ignores.\n\n"
    + block(
        subject="pol.prod-access.readonly.tenure",
        claim="Read-only prod access requires 2 weeks of tenure.",
        note='Doc says "Effective January 2026".',
    )
    + "\n"
    + block(
        subject="pol.prod-access.readonly.trigger",
        claim="Read-only prod access requires a completed 30-minute SRE pairing session.",
    )
    + "\n"
    + block(
        subject="pol.prod-access.urgent-exception",
        claim="On-call SRE may grant temporary 24h read-only access for a P1; pairing within 5 working days or auto-revoked.",
    )
)

ROUND1_PEOPLE = (
    "# People\n\n"
    + block(
        subject="people.role.head-of-engineering",
        claim="Anika Reddy (@anika) is Head of Engineering.",
        source="team-directory.md",
        authority="directory",
    )
    + block(
        subject="people.diego-sanchez.availability",
        claim="Diego Sanchez (SRE) is on parental leave through July 2026.",
        source="team-directory.md",
        authority="directory",
        valid_until="2026-08-01",
        observed_at="2026-01-15",
    )
)


def round2_prod_access() -> str:
    return (
        "# Prod access\n\n"
        + block(
            subject="pol.prod-access.readonly.tenure",
            claim="Read-only prod access requires 2 weeks of tenure.",
            valid_until="2026-05-15",
            status="superseded",
            superseded_by="pol.prod-access.readonly.tenure@2026-05-15",
        )
        + block(
            subject="pol.prod-access.readonly.tenure",
            effective_from="2026-05-15",
            claim="Read-only prod access requires 3 working days of tenure; request from day 4.",
            source="policy-update-2026-05-15.md",
        )
        + block(
            subject="pol.prod-access.readonly.trigger",
            claim="Read-only prod access requires a completed 30-minute SRE pairing session.",
            valid_until="2026-05-15",
            status="superseded",
            superseded_by="pol.prod-access.readonly.trigger@2026-05-15",
        )
        + block(
            subject="pol.prod-access.readonly.trigger",
            effective_from="2026-05-15",
            claim="Read-only prod access requires passing the Prod Access Foundations course; no SRE pairing.",
            source="policy-update-2026-05-15.md",
        )
        + block(
            subject="pol.prod-access.urgent-exception",
            claim="On-call SRE may grant temporary 24h read-only access for a P1.",
            valid_until="2026-05-15",
            status="superseded",
            superseded_by="pol.prod-access.urgent-exception@2026-05-15",
        )
        + block(
            subject="pol.prod-access.urgent-exception",
            effective_from="2026-05-15",
            claim="UNCLEAR: the 2026-05-15 policy does not mention the 24h urgent exception; ask Maya Singh or Carlos Mendes.",
            source="policy-update-2026-05-15.md",
            confidence="low",
        )
        + block(
            subject="pol.prod-access.readonly.legacy-grandfathering",
            effective_from="2026-05-15",
            valid_until="2026-07-01",
            claim="Engineers with old-style read-only access keep it through 2026-06-30.",
            source="policy-update-2026-05-15.md",
            status="superseded",
            superseded_by="pol.prod-access.readonly.legacy-grandfathering@2026-07-01",
        )
        + block(
            subject="pol.prod-access.readonly.legacy-grandfathering",
            effective_from="2026-07-01",
            claim="Old-style read-only access is no longer valid; the new certification is required.",
            source="policy-update-2026-05-15.md",
        )
    )


def round2_people() -> str:
    return (
        block(
            subject="people.role.head-of-engineering",
            claim="Anika Reddy (@anika) is Head of Engineering.",
            source="team-directory.md",
            authority="directory",
            valid_until="2026-04-15",
            status="superseded",
            superseded_by="people.role.head-of-engineering@2026-04-15",
        )
        + block(
            subject="people.role.head-of-engineering",
            effective_from="2026-04-15",
            claim="Yuki Tanaka is Head of Engineering.",
            source="team-directory-update.md",
            authority="directory",
        )
        + block(
            subject="people.diego-sanchez.availability",
            claim="Diego Sanchez (SRE) is on parental leave through July 2026.",
            source="team-directory.md",
            authority="directory",
            valid_until="2026-05-01",
            status="superseded",
            superseded_by="people.diego-sanchez.availability@2026-05-01",
        )
        + block(
            subject="people.diego-sanchez.availability",
            effective_from="2026-05-01",
            claim="Diego Sanchez returned from parental leave in May 2026 and is available.",
            source="team-directory-update.md",
            authority="directory",
            confidence="medium",
            note="Doc says May 2026 without a day.",
        )
    )


def kinds(issues):
    return sorted(i.kind for i in issues)


def test_parse_round1_store():
    facts, errors = parse_store({"/prod-access.md": ROUND1_PROD_ACCESS, "/people.md": ROUND1_PEOPLE})
    assert errors == []
    assert len(facts) == 5
    tenure = next(f for f in facts if f.subject == "pol.prod-access.readonly.tenure")
    assert tenure.id == "pol.prod-access.readonly.tenure@2026-01-01"
    assert tenure.effective_from == date(2026, 1, 1)
    assert tenure.valid_until is None
    assert tenure.superseded_by is None
    assert tenure.path == "/prod-access.md"
    assert tenure.note == 'Doc says "Effective January 2026".'
    assert tenure.line == 5


def test_round1_store_seen_on_today_flags_expired_leave():
    facts, _ = parse_store({"/prod-access.md": ROUND1_PROD_ACCESS, "/people.md": ROUND1_PEOPLE})
    issues = validate(facts, TODAY)
    assert kinds(issues) == ["expired_active"]
    assert issues[0].fact_id == "people.diego-sanchez.availability@2026-01-01"
    assert [f.subject for f in stale_facts(facts, TODAY)] == ["people.diego-sanchez.availability"]
    assert validate(facts, date(2026, 1, 15)) == []


def test_round2_store_is_clean_and_resolves_current_values():
    facts, errors = parse_store({"/prod-access.md": round2_prod_access(), "/people.md": round2_people()})
    assert errors == []
    assert validate(facts, TODAY) == []
    assert stale_facts(facts, TODAY) == []

    assert "3 working days" in current(facts, "pol.prod-access.readonly.tenure", TODAY).claim
    assert "2 weeks" in current(facts, "pol.prod-access.readonly.tenure", date(2026, 3, 1)).claim
    assert current(facts, "pol.prod-access.urgent-exception", TODAY).claim.startswith("UNCLEAR:")
    assert "Yuki" in current(facts, "people.role.head-of-engineering", TODAY).claim
    assert "no longer valid" in current(facts, "pol.prod-access.readonly.legacy-grandfathering", TODAY).claim
    assert "keep it" in current(facts, "pol.prod-access.readonly.legacy-grandfathering", date(2026, 6, 30)).claim

    active = active_facts(facts, TODAY)
    assert len(active) == 6
    assert all(f.status == "active" for f in active)


def test_history_explains_supersession():
    facts, _ = parse_store({"/prod-access.md": round2_prod_access()})
    h = history(facts, "pol.prod-access.readonly.trigger")
    assert [f.status for f in h] == ["superseded", "active"]
    assert h[0].valid_until == date(2026, 5, 15)
    text = explain_history(facts, "pol.prod-access.readonly.trigger")
    assert "[superseded] 2026-01-01 -> 2026-05-15: Read-only prod access requires a completed 30-minute SRE pairing" in text
    assert "[active] 2026-05-15 -> open" in text


def test_history_follows_links_across_subject_rename():
    text = block(
        subject="pol.old-name",
        valid_until="2026-05-15",
        status="superseded",
        superseded_by="pol.new-name@2026-05-15",
    ) + block(subject="pol.new-name", effective_from="2026-05-15")
    facts, _ = parse_file("/a.md", text)
    assert [f.id for f in history(facts, "pol.new-name")] == ["pol.old-name@2026-01-01", "pol.new-name@2026-05-15"]


def test_overwrite_without_supersession_is_conflict():
    text = block(subject="pol.prod-access.readonly.tenure", claim="2 weeks") + block(
        subject="pol.prod-access.readonly.tenure",
        effective_from="2026-05-15",
        claim="3 working days",
        source="policy-update-2026-05-15.md",
    )
    facts, _ = parse_file("/prod-access.md", text)
    assert kinds(validate(facts, TODAY)) == ["conflicting_active"]


def test_conflict_with_key_is_a_flagged_warning():
    text = block(subject="s.a", claim="x", id="s.a@2026-01-01a", conflict_with="s.a@2026-01-01b") + block(
        subject="s.a", claim="y", id="s.a@2026-01-01b", conflict_with="s.a@2026-01-01a"
    )
    facts, errors = parse_file("/a.md", text)
    assert errors == []
    assert facts[0].conflict_ids == ["s.a@2026-01-01b"]
    issues = validate(facts, TODAY)
    assert kinds(issues) == ["flagged_conflict"] and issues[0].severity == "warning"
    again, _ = parse_file("/x.md", "\n".join(render_fact(f) for f in facts))
    assert [f.conflict_with for f in again] == ["s.a@2026-01-01b", "s.a@2026-01-01a"]


def test_conflict_with_one_side_is_enough():
    text = block(subject="s.a", claim="x", id="s.a@2026-01-01a", conflict_with="s.a@2026-01-01b") + block(
        subject="s.a", claim="y", id="s.a@2026-01-01b"
    )
    facts, _ = parse_file("/a.md", text)
    assert kinds(validate(facts, TODAY)) == ["flagged_conflict"]


def test_legacy_conflict_note_still_flags():
    text = block(subject="s.a", claim="x", note="CONFLICT with s.a@2026-01-01b.", id="s.a@2026-01-01a") + block(
        subject="s.a", claim="y", note="CONFLICT with s.a@2026-01-01a", id="s.a@2026-01-01b"
    )
    facts, errors = parse_file("/a.md", text)
    assert errors == []
    assert facts[0].conflict_with == "s.a@2026-01-01b"
    assert kinds(validate(facts, TODAY)) == ["flagged_conflict"]


def test_conflict_with_errors():
    facts, errors = parse_file("/a.md", block(subject="s.a", conflict_with="Not An Id"))
    assert facts == [] and "invalid conflict_with" in errors[0].message
    facts, _ = parse_file("/a.md", block(subject="s.a", conflict_with="s.zzz@2026-01-01"))
    assert kinds(validate(facts, TODAY)) == ["dangling_conflict_with"]


def test_bounded_active_facts_do_not_conflict():
    text = block(subject="s.a", valid_until="2026-05-15") + block(subject="s.a", effective_from="2026-05-15")
    facts, _ = parse_file("/a.md", text)
    assert kinds(validate(facts, date(2026, 5, 1))) == []
    assert kinds(validate(facts, TODAY)) == ["expired_active"]


def test_different_scopes_do_not_conflict():
    text = block(subject="cust.sla", scope="tenant:acme") + block(subject="cust.sla", scope="tenant:globex")
    facts, _ = parse_file("/customers.md", text)
    assert validate(facts, TODAY) == []
    assert current(facts, "cust.sla", TODAY, scope="tenant:acme").scope == "tenant:acme"


def test_dangling_and_missing_superseded_by():
    text = block(subject="s.a", valid_until="2026-05-15", status="superseded", superseded_by="s.a@2099-01-01") + block(
        subject="s.b", valid_until="2026-05-15", status="superseded"
    )
    facts, _ = parse_file("/a.md", text)
    assert kinds(validate(facts, TODAY)) == ["dangling_superseded_by", "missing_superseded_by"]


def test_active_with_superseded_by_is_inconsistent():
    text = block(subject="s.a", superseded_by="s.b@2026-01-01") + block(subject="s.b")
    facts, _ = parse_file("/a.md", text)
    assert kinds(validate(facts, TODAY)) == ["inconsistent_status"]


def test_authority_inversion_handbook_cannot_supersede_policy():
    text = block(
        subject="pol.prod-access.readonly.provisioning-tool",
        claim="Access is filed via Okta.",
        valid_until="2026-02-01",
        status="superseded",
        superseded_by="pol.prod-access.readonly.provisioning-tool@2026-02-01",
    ) + block(
        subject="pol.prod-access.readonly.provisioning-tool",
        effective_from="2026-02-01",
        claim='Access is filed in "our IAM tool".',
        source="onboarding-handbook.md",
        authority="handbook",
    )
    facts, _ = parse_file("/prod-access.md", text)
    assert kinds(validate(facts, TODAY)) == ["authority_inversion"]


def test_supersession_gap_warning():
    text = block(subject="s.a", valid_until="2026-05-01", status="superseded", superseded_by="s.a@2026-05-15") + block(
        subject="s.a", effective_from="2026-05-15"
    )
    facts, _ = parse_file("/a.md", text)
    issues = validate(facts, TODAY)
    assert kinds(issues) == ["supersession_gap"]
    assert issues[0].severity == "warning"


def test_missing_provenance_is_a_validation_issue_not_parse_error():
    text = "```fact\nid: people.role.ceo\nsubject: people.role.ceo\nclaim: Someone is CEO.\nstatus: active\n```\n"
    facts, errors = parse_file("/people.md", text)
    assert errors == []
    assert facts[0].scope == "org"
    issues = validate(facts, TODAY)
    assert kinds(issues) == ["missing_provenance"]
    assert "source" in issues[0].message and "observed_at" in issues[0].message


def test_duplicate_id():
    text = block(subject="s.a") + block(subject="s.a", claim="other")
    facts, _ = parse_file("/a.md", text)
    assert "duplicate_id" in kinds(validate(facts, TODAY))


@pytest.mark.parametrize(
    "bad, needle",
    [
        ({"status": "current"}, "invalid status"),
        ({"authority": "wiki"}, "invalid authority"),
        ({"confidence": "very"}, "invalid confidence"),
        ({"effective_from": "January 2026"}, "effective_from"),
        ({"valid_until": "2026-6-30"}, "valid_until"),
        ({"scope": "Tenant ACME"}, "invalid scope"),
        ({"id": "Pol.Tenure"}, "invalid id"),
    ],
)
def test_strict_value_errors(bad, needle):
    kw = {"subject": "s.a", "id": "s.a"}
    kw.update(bad)
    facts, errors = parse_file("/a.md", block(**kw))
    assert facts == []
    assert len(errors) == 1 and needle in errors[0].message


def test_unknown_and_duplicate_keys_and_garbage_lines():
    text = "```fact\nid: s.a\nsubject: s.a\nclaim: x\nstatus: active\nstatsu: active\nclaim: y\njust words\n```\n"
    facts, errors = parse_file("/a.md", text)
    assert facts == []
    msgs = " | ".join(e.message for e in errors)
    assert "unknown key 'statsu'" in msgs
    assert "duplicate key 'claim'" in msgs
    assert "not a 'key: value' line" in msgs
    assert [e.line for e in errors] == [6, 7, 8]


def test_missing_required_key():
    facts, errors = parse_file("/a.md", "```fact\nid: s.a\nsubject: s.a\nstatus: active\n```\n")
    assert facts == [] and "missing required key 'claim'" in errors[0].message


def test_unterminated_block():
    facts, errors = parse_file("/a.md", "# t\n```fact\nid: s.a\nsubject: s.a\nclaim: x\nstatus: active\n")
    assert facts == [] and errors[0].message.startswith("unterminated") and errors[0].line == 2


def test_fact_like_block_with_wrong_info_string_is_reported():
    text = block(subject="s.a").replace("```fact", "```yaml")
    facts, errors = parse_file("/a.md", text)
    assert facts == [] and "use ```fact" in errors[0].message


def test_other_code_blocks_ignored():
    text = "```bash\ngh repo view --json owners payment-service\n```\n" + block(subject="s.a")
    facts, errors = parse_file("/a.md", text)
    assert errors == [] and len(facts) == 1


def test_claim_with_colons_and_continuation_lines():
    text = (
        "```fact\nid: s.a\nsubject: s.a\nclaim: Steps: open ticket; tag manager\n"
        "  and the SRE on rota.\nstatus: active\n```\n"
    )
    facts, errors = parse_file("/a.md", text)
    assert errors == []
    assert facts[0].claim == "Steps: open ticket; tag manager and the SRE on rota."


def test_indented_block_inside_list():
    text = "- item\n\n    ```fact\n    id: s.a\n    subject: s.a\n    claim: x\n    status: active\n    ```\n"
    facts, errors = parse_file("/a.md", text)
    assert errors == [] and facts[0].id == "s.a"


def test_optional_relation_keys():
    text = block(
        subject="people.role.head-of-engineering",
        entity="person:yuki-tanaka",
        predicate="holds-role",
        object_ref="Role:Head-of-Engineering",
    )
    facts, errors = parse_file("/people.md", text)
    assert errors == []
    f = facts[0]
    assert (f.entity, f.predicate, f.object_ref) == ("person:yuki-tanaka", "holds-role", "role:head-of-engineering")
    again, _ = parse_file("/x.md", render_fact(f))
    assert (again[0].entity, again[0].predicate, again[0].object_ref) == (f.entity, f.predicate, f.object_ref)

    facts, _ = parse_file("/people.md", block(subject="s.a"))
    assert facts[0].entity is None and facts[0].object_ref is None

    facts, errors = parse_file("/people.md", block(subject="s.a", entity="Yuki Tanaka"))
    assert facts == [] and "invalid entity" in errors[0].message


def test_null_spellings():
    text = block(subject="s.a", valid_until="", superseded_by="null")
    facts, errors = parse_file("/a.md", text)
    assert errors == []
    assert facts[0].valid_until is None and facts[0].superseded_by is None


def test_is_valid_at_bounds_are_half_open():
    facts, _ = parse_file("/a.md", block(subject="s.a", effective_from="2026-05-15", valid_until="2026-07-01"))
    f = facts[0]
    assert not is_valid_at(f, date(2026, 5, 14))
    assert is_valid_at(f, date(2026, 5, 15))
    assert is_valid_at(f, date(2026, 6, 30))
    assert not is_valid_at(f, date(2026, 7, 1))


def test_future_effective_fact_is_not_active_yet():
    facts, _ = parse_file("/a.md", block(subject="s.a", effective_from="2027-01-01"))
    assert active_facts(facts, TODAY) == []
    assert stale_facts(facts, TODAY) == facts


def test_render_roundtrip_and_supersede_helper():
    facts, _ = parse_store({"/prod-access.md": round2_prod_access(), "/people.md": round2_people()})
    rendered = "\n".join(render_fact(f) for f in facts)
    again, errors = parse_file("/x.md", rendered)
    assert errors == []
    strip = lambda f: (f.id, f.subject, f.claim, f.source, f.authority, f.effective_from, f.valid_until,
                       f.observed_at, f.confidence, f.status, f.superseded_by, f.scope, f.note)  # noqa: E731
    assert [strip(f) for f in again] == [strip(f) for f in facts]

    old, _ = parse_file("/a.md", block(subject="s.a"))
    new, _ = parse_file("/a.md", block(subject="s.a", effective_from="2026-05-15"))
    replaced = supersede(old[0], new[0])
    assert old[0].status == "active"
    assert replaced.status == "superseded" and replaced.valid_until == date(2026, 5, 15)
    assert validate([replaced, new[0]], TODAY) == []


def test_prompt_example_parses_and_mentions_today():
    from prompts import MEMORY_SCHEMA_VERSION, SYSTEM_PROMPT

    assert MEMORY_SCHEMA_VERSION == "im-facts/1"
    assert "Today's date: YYYY-MM-DD" in SYSTEM_PROMPT
    assert "memq.py" in SYSTEM_PROMPT and "--check" in SYSTEM_PROMPT
    facts, errors = parse_file("/prompt", SYSTEM_PROMPT)
    assert errors == [] and len(facts) == 1
    assert validate(facts, TODAY) == []


def test_fact_contract_field_order():
    from dataclasses import fields

    names = [f.name for f in fields(Fact)]
    assert names[:13] == [
        "id", "subject", "claim", "source", "authority", "effective_from", "valid_until",
        "observed_at", "confidence", "status", "superseded_by", "scope", "path",
    ]


def test_continuation_line_starting_with_hash_is_kept():
    text = (
        "```fact\nid: a@2026-01-01\nsubject: a\nclaim: Requests go through\n  #sre-access-requests in Slack.\n"
        "# a comment\nstatus: active\n```\n"
    )
    facts, errors = parse_file("/a.md", text)
    assert not errors
    assert facts[0].claim == "Requests go through #sre-access-requests in Slack."


def test_origin_and_trust_values():
    facts, errors = parse_file("/a.md", block(subject="s.a", origin="doc", trust="verified"))
    assert errors == [] and (facts[0].origin, facts[0].trust) == ("doc", "verified")
    facts, errors = parse_file("/a.md", block(subject="s.a", trust="high"))
    assert facts == [] and "invalid trust" in errors[0].message


def test_prompt_forbids_agent_trust():
    from prompts import SYSTEM_PROMPT

    assert "Never write `trust`" in SYSTEM_PROMPT


def _chain_block(day, successor, status="superseded", until="2026-06-01"):
    return (
        f"```fact\nid: s@{day}\nsubject: s\nclaim: Value as of {day}.\nsource: a.md\nauthority: policy\n"
        f"effective_from: {day}\nvalid_until: {until}\nobserved_at: 2026-12-09\nstatus: {status}\n"
        f"superseded_by: {successor}\n```\n"
    )


def test_supersession_cycle_is_an_error():
    text = _chain_block("2026-01-01", "s@2026-05-15", until="2026-05-15") + _chain_block("2026-05-15", "s@2026-01-01")
    facts, errors = parse_file("/a.md", text)
    assert not errors
    cyc = [i for i in validate(facts, date(2026, 12, 9)) if i.kind == "supersession_cycle"]
    assert {i.fact_id for i in cyc} == {"s@2026-01-01", "s@2026-05-15"}
    assert all(i.severity == "error" for i in cyc)


def test_linear_chain_is_not_a_cycle_and_retracted_fact_has_no_gap_warning():
    text = (
        _chain_block("2026-01-01", "s@2026-05-15", until="2026-05-15")
        + _chain_block("2026-08-01", "s@2026-05-15", status="retracted", until="2026-08-02")
        + _chain_block("2026-05-15", "none", status="active", until="open")
    )
    facts, errors = parse_file("/a.md", text)
    assert not errors
    kinds = {i.kind for i in validate(facts, date(2026, 12, 9))}
    assert "supersession_cycle" not in kinds
    assert "supersession_gap" not in kinds
