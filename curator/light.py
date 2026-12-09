from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import date
from typing import Any

from memory_facts import AUTHORITY_RANK, Fact, parse_store, render_fact
from curator.staging import Proposal, save_proposals

MAX_TRANSCRIPT_CHARS = 60_000


def _norm_claim(claim: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", claim.lower()).strip()


def _signature(f: Fact) -> str:
    return render_fact(f)


def dedupe_proposals(files: dict[str, str], *, scope: str, target_store_id: str, run_id: str) -> list[Proposal]:
    """Deterministic, lossless dedupe. Exact copies of a block collapse; same-claim twins get the weaker one retracted."""
    facts, _ = parse_store(files)
    out: list[Proposal] = []
    by_id: dict[tuple[str, str], list[Fact]] = defaultdict(list)
    for f in facts:
        by_id[(f.scope, f.id)].append(f)
    for (fscope, fid), group in sorted(by_id.items()):
        if len(group) < 2:
            continue
        if len({_signature(f) for f in group}) == 1:
            out.append(Proposal(
                op="merge", phase="light", run_id=run_id, scope=scope, target_store_id=target_store_id,
                fact_blocks=[render_fact(group[0])], replaces=[fid], flags=["exact-duplicate"],
                rationale=f"{len(group)} byte-identical copies of {fid}; keep the first",
                origin="system", trust="high",
                evidence={"source": "dedupe", "locations": [f"{f.path}:{f.line}" for f in group]},
            ))
    twins: dict[tuple[str, str, str], list[Fact]] = defaultdict(list)
    for group in by_id.values():
        f = group[0]
        if f.status == "active" and len({_signature(g) for g in group}) == 1:
            twins[(f.scope, f.subject, _norm_claim(f.claim))].append(f)
    for (_, subject, _), group in sorted(twins.items()):
        if len(group) < 2:
            continue
        ranked = sorted(group, key=lambda f: (-(AUTHORITY_RANK.get(f.authority or "", -1)),
                                              f.effective_from or f.observed_at or date.max,
                                              f.id))
        keep, drop = ranked[0], ranked[1:]
        out.append(Proposal(
            op="merge", phase="light", run_id=run_id, scope=scope, target_store_id=target_store_id,
            fact_blocks=[render_fact(keep)], replaces=[keep.id, *[d.id for d in drop]], flags=["same-claim"],
            subject=subject, rationale=f"same subject and claim; keep {keep.id} ({keep.authority}), retract the rest as duplicates",
            origin="system", trust="high",
            evidence={"source": "dedupe", "locations": [f"{f.path}:{f.line}" for f in group]},
        ))
    return out


def _content_text(content: Any) -> str:
    parts = []
    for block in content or []:
        text = getattr(block, "text", None) if not isinstance(block, dict) else block.get("text")
        if text:
            parts.append(text)
    return "\n".join(parts)


def transcript(client: Any, session_id: str, max_chars: int = MAX_TRANSCRIPT_CHARS) -> str:
    lines = [f"# Transcript {session_id}", ""]
    try:
        meta = client.beta.sessions.retrieve(session_id)
        lines.append(f"metadata: {json.dumps(dict(getattr(meta, 'metadata', {}) or {}), sort_keys=True)}")
        lines.append("")
    except Exception:
        pass
    for ev in client.beta.sessions.events.list(session_id, order="asc", limit=100):
        t = getattr(ev, "type", "")
        if t == "user.message":
            lines += ["## USER", _content_text(getattr(ev, "content", None)), ""]
        elif t == "agent.message":
            lines += ["## AGENT", _content_text(getattr(ev, "content", None)), ""]
        elif t == "agent.tool_use":
            inp = dict(getattr(ev, "input", {}) or {})
            lines.append(f"- tool {getattr(ev, 'name', '?')}: {json.dumps(inp)[:600]}")
        elif t in ("agent.tool_result", "user.tool_result"):
            body = _content_text(getattr(ev, "content", None))
            if body:
                lines.append(f"  -> {body[:400]}")
    text = "\n".join(lines)
    if len(text) > max_chars:
        text = text[: max_chars // 2] + "\n\n[... transcript truncated ...]\n\n" + text[-max_chars // 2:]
    return text


def run(client: Any, cfg: Any, target_io: Any, staging_io: Any) -> dict[str, Any]:
    files = target_io.read_all()
    proposals = dedupe_proposals(files, scope=cfg.scope, target_store_id=cfg.target_store_id, run_id=cfg.run_id)
    save_proposals(staging_io, proposals)
    cfg.log(f"[curator]   dedupe: {len(proposals)} merge proposal(s)")
    sessions: dict[str, str] = {}
    if cfg.use_llm and cfg.session_ids:
        from curator.llm import collect_staged, run_curator_session
        from curator.prompts import LIGHT_SYSTEM

        transcripts = {f"{sid}.md": transcript(client, sid) for sid in cfg.session_ids}
        res = run_curator_session(
            client, cfg, phase="light", model=cfg.light_model, system=LIGHT_SYSTEM, files=transcripts,
            message=("Extract candidate memory changes from the transcripts above and stage them as proposal files "
                     f"named light-<op>-<slug>.md. The memory scope is {cfg.scope}: only propose facts that belong to it."),
        )
        sessions["light"] = res.session_id
        llm_props = collect_staged(staging_io, cfg, "light")
        known = {p.id for p in proposals}
        proposals += [p for p in llm_props if p.id not in known]
    return {"proposals": proposals, "sessions": sessions}
