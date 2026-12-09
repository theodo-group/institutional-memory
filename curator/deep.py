from __future__ import annotations

import re
from dataclasses import replace
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from memory_facts import Fact, _iter_blocks, parse_store, render_fact, supersede, validate
from curator.staging import (ApplyReport, PHASES, Proposal, is_python_authored, load_proposals, sanitize_untrusted,
                             save_proposals, save_report)

ARCHIVE_PATH = "/archive.md"
THEMES_PATH = "/themes.md"
OP_ORDER = ("merge", "retract", "supersede", "add", "promote", "prune", "summary")
NEEDS_REVIEW = "needs-review"
DEFAULT_PATHS = {"pol": "/policies.md", "proc": "/processes.md", "people": "/people.md", "svc": "/services.md",
                 "cust": "/customer.md", "gap": "/gaps.md"}


class ApplyError(Exception):
    pass


def _errors(files: dict[str, str], today: date) -> int:
    facts, _ = parse_store(files)
    return sum(1 for i in validate(facts, today) if i.severity == "error")


def _spans(text: str) -> dict[int, int]:
    return {b.line: b.line + len(b.lines) + 1 for b in _iter_blocks("", text) if b.terminated}


def _splice(text: str, fact: Fact, new_block: str | None) -> str:
    spans = _spans(text)
    if fact.line not in spans:
        raise ApplyError(f"cannot locate block for {fact.id} in {fact.path}")
    lines = text.split("\n")
    lines[fact.line - 1: spans[fact.line]] = [] if new_block is None else new_block.split("\n")
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines))


def _append(text: str | None, block: str, header: str | None = None) -> str:
    text = text if text is not None else (f"{header}\n" if header else "")
    sep = "" if not text else ("\n" if text.endswith("\n") else "\n\n")
    return f"{text}{sep}{block.rstrip()}\n"


def _by_id(files: dict[str, str]) -> dict[str, list[Fact]]:
    facts, _ = parse_store(files)
    out: dict[str, list[Fact]] = {}
    for f in facts:
        out.setdefault(f.id, []).append(f)
    return out


def _one(index: dict[str, list[Fact]], fid: str) -> Fact:
    got = index.get(fid)
    if not got:
        raise ApplyError(f"fact {fid} not found in target store")
    return got[0]


def _default_path(files: dict[str, str], f: Fact) -> str:
    facts, _ = parse_store(files)
    for other in facts:
        if other.subject == f.subject:
            return other.path
    head = f.subject.split(".")[0]
    return DEFAULT_PATHS.get(head, "/curated.md")


def _scope_ok(f: Fact, scope: str) -> bool:
    return (f.scope or "org") == scope


def apply_proposal(files: dict[str, str], p: Proposal, today: date) -> dict[str, str]:
    """Pure: return the store files after applying one proposal. Never deletes a fact or a file."""
    after = dict(files)
    index = _by_id(after)

    def note(f: Fact, text: str) -> str:
        return f"{f.note}; {text}" if f.note else text

    if p.op in ("add", "promote"):
        if not p.facts:
            raise ApplyError(f"{p.op} has no fact blocks")
        for f in p.facts:
            if f.id in index:
                raise ApplyError(f"{f.id} already present")
            if not _scope_ok(f, p.scope):
                raise ApplyError(f"{f.id} has scope {f.scope}, target scope is {p.scope}")
            path = p.target_path or _default_path(after, f)
            after[path] = _append(after.get(path), render_fact(f), f"# {path.strip('/').removesuffix('.md')}\n")
            index = _by_id(after)
    elif p.op == "supersede":
        if not p.facts or not p.replaces:
            raise ApplyError("supersede needs new fact blocks and replaces ids")
        for old_id in p.replaces:
            old = _one(index, old_id)
            new = next((f for f in p.facts if f.subject == old.subject), None)
            if new is None:
                raise ApplyError(f"no new fact with subject {old.subject}")
            if not _scope_ok(new, p.scope):
                raise ApplyError(f"{new.id} has scope {new.scope}, target scope is {p.scope}")
            if old.status != "active":
                raise ApplyError(f"{old_id} is {old.status}, not active")
            if new.authority_rank < old.authority_rank:
                raise ApplyError(f"authority {new.authority} < {old.authority}: lower authority never supersedes")
            if old.effective_from and new.effective_from and new.effective_from <= old.effective_from:
                raise ApplyError(f"{new.id} is not newer than {old_id}")
            text = _splice(after[old.path], old, render_fact(supersede(old, new)))
            if new.id not in index:
                text = _append(text, render_fact(new))
            after[old.path] = text
            index = _by_id(after)
    elif p.op == "retract":
        for fid in p.replaces:
            old = _one(index, fid)
            if old.status == "retracted":
                continue
            new = replace(old, status="retracted", note=note(old, f"retracted {today.isoformat()} by curator: {p.rationale or p.reason}"))
            after[old.path] = _splice(after[old.path], old, render_fact(new))
            index = _by_id(after)
    elif p.op == "merge":
        if "exact-duplicate" in p.flags:
            for fid in p.replaces:
                if len({render_fact(c) for c in index.get(fid, [])}) != 1:
                    raise ApplyError(f"copies of {fid} are no longer identical")
                while len(index.get(fid, [])) > 1:
                    dup = index[fid][-1]
                    after[dup.path] = _splice(after[dup.path], dup, None)
                    index = _by_id(after)
        else:
            canonical = p.fact
            if canonical is None:
                raise ApplyError("merge has no canonical fact block")
            if canonical.id not in index:
                after = apply_proposal(after, replace(p, op="add", fact_blocks=[render_fact(canonical)], replaces=[]), today)
                index = _by_id(after)
            for fid in p.replaces:
                if fid == canonical.id:
                    continue
                dup = _one(index, fid)
                if dup.status != "active":
                    continue
                new = replace(dup, status="retracted", note=note(dup, f"duplicate of {canonical.id}, merged {today.isoformat()}"))
                after[dup.path] = _splice(after[dup.path], dup, render_fact(new))
                index = _by_id(after)
    elif p.op == "prune":
        for fid in p.replaces:
            old = _one(index, fid)
            block = render_fact(old)
            after[old.path] = _splice(after[old.path], old, None)
            after[ARCHIVE_PATH] = _append(after.get(ARCHIVE_PATH), block,
                                          "# Archive\n\nFacts pruned from topic files by the curator. History is kept here.\n")
            index = _by_id(after)
    elif p.op == "summary":
        if not p.body.strip():
            raise ApplyError("empty summary")
        if "```" in p.body:
            raise ApplyError("summary body may not contain fenced blocks")
        title = p.subject or p.id
        section = f"## {title}\n\n_Updated {today.isoformat()} by curator run {p.run_id}. Derived from fact blocks; not a source._\n\n{p.body.strip()}\n"
        text = after.get(THEMES_PATH) or "# Themes\n\nCurated per-entity summaries (REM pass). Fact blocks remain the source of truth.\n"
        pattern = re.compile(rf"^## {re.escape(title)}\n.*?(?=^## |\Z)", re.S | re.M)
        text = pattern.sub(lambda _: section + "\n", text) if pattern.search(text) else _append(text, section)
        after[THEMES_PATH] = text
    else:
        raise ApplyError(f"unsupported op {p.op}")
    lost = set(files) - set(after)
    if lost:
        raise ApplyError(f"would delete files {sorted(lost)}")
    return after


def _index_rows(files: dict[str, str], before: dict[str, str], today: date) -> dict[str, str]:
    index_path = next((p for p in files if p.rsplit("/", 1)[-1] == "INDEX.md"), None)
    new_paths = sorted(set(files) - set(before) - {index_path})
    if not index_path or not new_paths:
        return files
    text = files[index_path]
    rows = []
    for path in new_paths:
        name = path.lstrip("/")
        if name in text:
            continue
        topic = {"themes.md": "curated entity summaries (derived)", "archive.md": "pruned facts (history)"}.get(name, "curated facts")
        rows.append(f"| {name} | {topic} | - | {today.isoformat()} |")
    if rows:
        out = dict(files)
        out[index_path] = text.rstrip("\n") + "\n" + "\n".join(rows) + "\n"
        return out
    return files


def _provenance_gate(p: Proposal, existing: list[Fact], today: date, human_ok: bool = False) -> tuple[bool, str]:
    try:
        from curator import provenance
    except ImportError:
        return True, ""
    for f in p.facts:
        provenance.tag(f)
    if p.facts:
        p.origin = p.origin or p.facts[0].origin
        p.trust = p.trust or p.facts[0].trust
        p.sync_blocks()
    if p.op == "supersede":
        for f in p.facts:
            d = provenance.adjudicate(f, existing, today)
            if not d.accepted:
                return False, f"provenance: {d.reason}"
    if p.op in ("add", "promote"):
        _, flagged = provenance.filter_promotable([p], existing, today)
        contradicts = [fl for fl in p.flags if fl.startswith(provenance.CONTRADICTS_PREFIX)]
        if contradicts:
            return False, f"provenance: add contradicts existing {', '.join(contradicts)}; needs a supersede"
        if flagged and not human_ok:
            return False, f"{NEEDS_REVIEW}: untrusted origin {p.facts[0].origin}/{p.facts[0].trust}; a human must --accept it"
    return True, ""


def _usage(cfg: Any, files: dict[str, str]) -> list[Proposal]:
    try:
        from curator import usage
    except ImportError:
        return []
    db = Path(getattr(cfg, "usage_db", None) or usage.db_path())
    if not db.exists():
        return []
    try:
        conn = usage.connect(db)
        facts, _ = parse_store(files)
        mine = {f.id for f in facts}
        now = datetime.combine(cfg.today, datetime.min.time(), tzinfo=timezone.utc)
        out = []
        for up in usage.usage_proposals(facts, conn, now=now):
            if not isinstance(up, Proposal):
                continue
            if not set(up.replaces) <= mine:
                continue
            up.phase, up.run_id, up.scope, up.target_store_id = "deep", cfg.run_id, cfg.scope, cfg.target_store_id
            up.origin, up.trust = "system", "medium"
            up.score = up.evidence.get("score")
            if up.op == "promote" and not up.fact_blocks:
                up.status, up.reason = "staged", "usage promote is advisory (no target scope); kept for review"
                up.flags.append(NEEDS_REVIEW)
            up.id = up.default_id()
            out.append(up)
        return out
    except Exception as exc:
        cfg.log(f"[curator]   usage scoring unavailable: {exc}")
        return []


def _needs_review(p: Proposal) -> str | None:
    if p.op == "retract" and p.origin != "system":
        return "LLM-proposed retraction: a human must accept it"
    if p.op == "merge" and p.phase != "light":
        return "non-deterministic merge: a human must accept it"
    if p.op == "merge" and not ({"exact-duplicate", "same-claim"} & set(p.flags)):
        return "merge without dedupe evidence: a human must accept it"
    if p.op == "promote" and not p.fact_blocks:
        return "advisory promote"
    return None


def _loss(before: dict[str, str], after: dict[str, str]) -> float:
    b = {(f.scope, f.id) for f in parse_store(before)[0]}
    a = {(f.scope, f.id) for f in parse_store(after)[0]}
    return len(b - a) / len(b) if b else 0.0


def _changed(before: dict[str, str], after: dict[str, str]) -> list[str]:
    return sorted(p for p in after if after[p] != before.get(p))


def decide(proposals: list[Proposal], files: dict[str, str], today: date, *, approve: str = "auto",
           accept: Iterable[str] = (), report: ApplyReport | None = None, guard: Any = None, fallback: Any = None) -> tuple[dict[str, str], list[Proposal]]:
    """Run proposals through gates and the safety guard, one at a time, on an in-memory copy. Returns final files."""
    if guard is None or fallback is None:
        from curator import safety
        guard = guard or safety.guard
        fallback = fallback or safety.append_only_fallback
    report = report or ApplyReport(run_id="", scope="", target_store_id="")
    current = dict(files)
    accepted: list[Proposal] = []
    human_ok = set(accept)
    for p in sorted(proposals, key=lambda p: (PHASES.index(p.phase) if p.phase in PHASES else 9,
                                              OP_ORDER.index(p.op) if p.op in OP_ORDER else 9, p.id)):
        if p.status in ("rejected", "applied"):
            report.skipped[p.id] = f"already {p.status}: {p.reason}"[:300]
            continue
        if approve == "manual" and p.id not in human_ok:
            report.skipped[p.id] = "awaiting manual approval (--accept <id>)"
            continue
        if p.id not in human_ok:
            why = _needs_review(p)
            if why:
                if NEEDS_REVIEW not in p.flags:
                    p.flags.append(NEEDS_REVIEW)
                p.reason = why
                report.skipped[p.id] = why
                continue
        facts, _ = parse_store(current)
        ok, why = _provenance_gate(p, facts, today, human_ok=p.id in human_ok)
        if not ok and why.startswith(NEEDS_REVIEW):
            if NEEDS_REVIEW not in p.flags:
                p.flags.append(NEEDS_REVIEW)
            p.reason = why
            report.skipped[p.id] = why
            continue
        if not ok:
            p.status, p.reason = "rejected", why
            report.rejected[p.id] = why
            continue
        try:
            after = apply_proposal(current, p, today)
        except ApplyError as exc:
            p.status, p.reason = "rejected", f"not applicable: {exc}"
            report.rejected[p.id] = p.reason
            continue
        verdict = guard(current, after, today)
        record: dict[str, Any] = {
            "op": p.op, "guard_ok": bool(verdict.ok), "violations": list(verdict.violations),
            "loss_ratio": _loss(current, after), "files": _changed(current, after),
            "fallback_used": False, "fallback_ok": None, "fallback_violations": [], "outcome": "accepted",
        }
        report.verdicts[p.id] = record
        if verdict.ok:
            current = after
            p.status, p.reason = "accepted", "guard ok"
            accepted.append(p)
            continue
        salvaged = fallback(current, after, today)
        fb_verdict = guard(current, salvaged, today) if salvaged != current else None
        record.update(fallback_used=True, fallback_ok=bool(fb_verdict and fb_verdict.ok),
                      fallback_violations=list(fb_verdict.violations) if fb_verdict else ["fallback produced no change"])
        if fb_verdict is not None and fb_verdict.ok:
            record.update(outcome="accepted-fallback", files=_changed(current, salvaged), loss_ratio=_loss(current, salvaged))
            current = salvaged
            p.status, p.reason = "accepted", "append-only fallback: " + "; ".join(verdict.violations)
            p.flags.append("append-only-fallback")
            report.fallback.append(p.id)
            accepted.append(p)
            continue
        record["outcome"] = "rejected"
        p.status, p.reason = "rejected", "guard: " + "; ".join(verdict.violations)
        report.rejected[p.id] = p.reason
    return current, accepted


def write_changes(target_io: Any, before: dict[str, str], after: dict[str, str]) -> list[dict[str, Any]]:
    writes = []
    for path in sorted(after):
        if after[path] == before.get(path):
            continue
        action = target_io.write(path, after[path], expected=before.get(path))
        writes.append({"path": path, "action": action, "chars_before": len(before.get(path, "")),
                       "chars_after": len(after[path])})
    return writes


def run(client: Any, cfg: Any, target_io: Any, staging_io: Any) -> tuple[list[Proposal], ApplyReport]:
    report = ApplyReport(run_id=cfg.run_id, scope=cfg.scope, target_store_id=cfg.target_store_id, dry_run=cfg.dry_run)
    before = target_io.read_all()
    proposals = load_proposals(staging_io, cfg.run_id, scope=cfg.scope, target_store_id=cfg.target_store_id)
    for p in proposals:
        p.scope, p.target_store_id = cfg.scope, cfg.target_store_id
        if not is_python_authored(p):
            sanitize_untrusted(p)
        if p.status == "accepted":
            p.status = "staged"
    usage_props = _usage(cfg, before)
    proposals += [u for u in usage_props if u.id not in {p.id for p in proposals}]
    facts, _ = parse_store(before)
    report.facts_before, report.errors_before = len(facts), _errors(before, cfg.today)

    after, accepted = decide(proposals, before, cfg.today, approve=cfg.approve, accept=cfg.accept, report=report)
    after = _index_rows(after, before, cfg.today)
    facts_after, _ = parse_store(after)
    report.facts_after, report.errors_after = len(facts_after), _errors(after, cfg.today)

    if accepted and not cfg.dry_run and after != before:
        try:
            from curator import safety
            report.snapshot = str(safety.snapshot(client, cfg.target_store_id, f"curator-{cfg.run_id}"))
        except Exception as exc:
            report.snapshot = None
            for p in accepted:
                p.status, p.reason = "staged", f"not applied: snapshot failed ({exc})"
            report.rejected["*"] = f"snapshot failed, nothing written: {exc}"
            accepted = []
        if accepted:
            try:
                report.writes = write_changes(target_io, before, after)
                for p in accepted:
                    p.status = "applied"
                    report.applied.append(p.id)
                    if p.id in report.verdicts:
                        report.verdicts[p.id]["outcome"] = "applied" + (
                            "-fallback" if report.verdicts[p.id]["fallback_used"] else "")
            except Exception as exc:
                report.rejected["*"] = f"write failed (snapshot {report.snapshot} restores): {exc}"
                for p in accepted:
                    p.status, p.reason = "staged", f"write failed: {exc}"
    else:
        report.applied = [p.id for p in accepted] if cfg.dry_run else []
    save_proposals(staging_io, proposals)
    save_report(staging_io, report)
    return proposals, report
