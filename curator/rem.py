from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any

from memory_facts import Fact, is_valid_at, parse_store, validate
from curator.staging import Proposal, save_proposals

THEMES_PATH = "/themes.md"
MIN_GROUP = 2


def entity_key(f: Fact) -> str:
    if f.entity:
        return f.entity
    parts = f.subject.split(".")
    return ".".join(parts[:2]) if len(parts) > 1 else f.subject


def entity_groups(facts: list[Fact], min_size: int = MIN_GROUP) -> dict[str, list[Fact]]:
    groups: dict[str, list[Fact]] = defaultdict(list)
    for f in facts:
        if f.status != "retracted":
            groups[entity_key(f)].append(f)
    return {k: sorted(v, key=lambda f: (f.subject, f.effective_from or date.min)) for k, v in sorted(groups.items())
            if len(v) >= min_size}


def deterministic_summary(entity: str, facts: list[Fact], today: date) -> str:
    current = [f for f in facts if f.status == "active" and is_valid_at(f, today)]
    lines = [f"Current as of {today.isoformat()}:"]
    for f in current:
        rel = f" ({f.predicate} {f.object_ref})" if f.predicate and f.object_ref else ""
        lines.append(f"- {f.claim}{rel} [{f.id}]")
    past = [f for f in facts if f.status == "superseded"]
    if past:
        lines.append("History: " + "; ".join(
            f"{f.subject} until {f.valid_until.isoformat() if f.valid_until else '?'} -> {f.superseded_by}" for f in past))
    return "\n".join(lines)


def summary_proposal(entity: str, body: str, facts: list[Fact], cfg: Any) -> Proposal:
    slug = entity.replace(":", "-")
    return Proposal(
        op="summary", phase="rem", run_id=cfg.run_id, scope=cfg.scope, target_store_id=cfg.target_store_id,
        id=f"rem-summary-{slug}", subject=entity, body=body, target_path=THEMES_PATH,
        rationale=f"theme summary for {entity} over {len(facts)} fact(s)", origin="system", trust="medium",
        evidence={"source": "rem", "entity": entity, "fact_ids": [f.id for f in facts]},
    )


def run(client: Any, cfg: Any, target_io: Any, staging_io: Any) -> dict[str, Any]:
    facts, _ = parse_store(target_io.read_all())
    groups = entity_groups(facts)
    issues = [i for i in validate(facts, cfg.today) if i.severity == "error"]
    sessions: dict[str, str] = {}
    proposals: list[Proposal] = []
    if cfg.use_llm and groups:
        from curator.llm import collect_staged, run_curator_session
        from curator.prompts import REM_SYSTEM

        group_lines = [f"- {e}: {', '.join(f.id for f in fs)}" for e, fs in groups.items()]
        issue_lines = [f"- {i.kind} {i.fact_id}: {i.message}" for i in issues] or ["- none"]
        res = run_curator_session(
            client, cfg, phase="rem", model=cfg.rem_model, system=REM_SYSTEM,
            message=("Entity groups (write one summary proposal per group, file name "
                     "rem-summary-<entity with ':' replaced by '-'>.md):\n" + "\n".join(group_lines)
                     + "\n\nValidator errors in the target store:\n" + "\n".join(issue_lines)),
        )
        sessions["rem"] = res.session_id
        proposals = collect_staged(staging_io, cfg, "rem")
        by_slug = {f"rem-summary-{e.replace(':', '-')}": e for e in groups}
        for p in proposals:
            if p.op == "summary":
                p.target_path = THEMES_PATH
                p.subject = by_slug.get(p.id) or p.subject or p.evidence.get("entity") or p.id.removeprefix("rem-summary-")
        save_proposals(staging_io, proposals)
    have = {p.id for p in proposals}
    fallback = [summary_proposal(e, deterministic_summary(e, fs, cfg.today), fs, cfg) for e, fs in groups.items()
                if f"rem-summary-{e.replace(':', '-')}" not in have]
    save_proposals(staging_io, fallback)
    return {"proposals": proposals + fallback, "sessions": sessions}
