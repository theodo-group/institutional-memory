"""
Typed, bitemporal facts stored as fenced ```fact blocks in markdown memory files.

Format (schema im-facts/1) is documented in docs/memory-schema.md and taught to
the agent by prompts.py. This module parses a memory store snapshot strictly and
validates it against a given "today".
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import date

SCHEMA_VERSION = "im-facts/1"

AUTHORITY_RANK: dict[str, int] = {
    "policy": 4,
    "directory": 3,
    "handbook": 2,
    "user": 1,
    "inferred": 0,
}
STATUSES = ("active", "superseded", "retracted")
CONFIDENCES = ("high", "medium", "low")
ORIGINS = ("user", "session", "doc", "system")
TRUSTS = ("verified", "unverified", "untrusted")

REQUIRED_KEYS = ("id", "subject", "claim", "status")
PROVENANCE_KEYS = ("source", "authority", "effective_from", "observed_at")
RELATION_KEYS = ("entity", "predicate", "object_ref")
OPTIONAL_KEYS = ("valid_until", "confidence", "superseded_by", "conflict_with", "scope", "note") + RELATION_KEYS + ("origin", "trust")
ALL_KEYS = REQUIRED_KEYS + PROVENANCE_KEYS + OPTIONAL_KEYS

NULL_VALUES = {"", "none", "null", "open", "-", "n/a"}

ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*(@\d{4}-\d{2}-\d{2}[a-z0-9]*)?$")
SUBJECT_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
SCOPE_RE = re.compile(r"^[a-z]+(:[a-z0-9._-]+)?$")
REF_RE = re.compile(r"^[a-z]+:[a-z0-9._-]+$")
PREDICATE_RE = re.compile(r"^[a-z][a-z0-9_-]*$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
LEGACY_CONFLICT_RE = re.compile(r"CONFLICT with ([a-z0-9][a-z0-9._@-]*[a-z0-9])")
KV_RE = re.compile(r"^([a-z_]+)\s*:\s?(.*)$")
FENCE_RE = re.compile(r"^(\s*)(`{3,}|~{3,})\s*([^\s`]*)\s*$")


@dataclass
class Fact:
    id: str
    subject: str
    claim: str
    source: str | None
    authority: str | None
    effective_from: date | None
    valid_until: date | None
    observed_at: date | None
    confidence: str | None
    status: str
    superseded_by: str | None
    scope: str
    path: str
    note: str | None = None
    line: int = 0
    entity: str | None = None
    predicate: str | None = None
    object_ref: str | None = None
    conflict_with: str | None = None
    origin: str | None = None
    trust: str | None = None

    @property
    def conflict_ids(self) -> list[str]:
        return [x.strip() for x in (self.conflict_with or "").split(",") if x.strip()]

    @property
    def authority_rank(self) -> int:
        return AUTHORITY_RANK.get(self.authority or "", -1)


@dataclass
class ParseError:
    path: str
    line: int
    message: str


@dataclass
class Issue:
    kind: str
    severity: str
    fact_id: str | None
    path: str | None
    message: str


@dataclass
class _Block:
    path: str
    line: int
    info: str
    lines: list[tuple[int, str]] = field(default_factory=list)
    terminated: bool = False
    indent: int = 0


def _iter_blocks(path: str, text: str) -> list[_Block]:
    blocks: list[_Block] = []
    current: _Block | None = None
    fence = ""
    for lineno, raw in enumerate(text.splitlines(), start=1):
        m = FENCE_RE.match(raw)
        if current is None:
            if m:
                fence = m.group(2)
                current = _Block(path=path, line=lineno, info=m.group(3).lower(), indent=len(m.group(1)))
            continue
        if m and m.group(2).startswith(fence[0]) and len(m.group(2)) >= len(fence) and not m.group(3):
            current.terminated = True
            blocks.append(current)
            current = None
            continue
        prefix = raw[: current.indent]
        current.lines.append((lineno, raw[current.indent :] if not prefix.strip() else raw))
    if current is not None:
        blocks.append(current)
    return blocks


def _looks_like_fact(block: _Block) -> bool:
    keys = {m.group(1) for _, raw in block.lines if (m := KV_RE.match(raw.strip()))}
    return {"id", "claim"} <= keys


def _parse_date(value: str) -> date:
    if not DATE_RE.match(value):
        raise ValueError(f"expected YYYY-MM-DD, got {value!r}")
    return date.fromisoformat(value)


def _parse_block(block: _Block, errors: list[ParseError]) -> Fact | None:
    def err(line: int, msg: str) -> None:
        errors.append(ParseError(block.path, line, msg))

    if not block.terminated:
        err(block.line, "unterminated ```fact block")
        return None

    values: dict[str, tuple[int, str]] = {}
    ok = True
    last_key: str | None = None
    for lineno, raw in block.lines:
        stripped = raw.strip()
        if not stripped:
            continue
        if raw[:1] in (" ", "\t") and last_key is not None:
            first, prev = values[last_key]
            values[last_key] = (first, f"{prev} {stripped}".strip())
            continue
        if stripped.startswith("#"):
            continue
        m = KV_RE.match(stripped)
        if not m:
            err(lineno, f"not a 'key: value' line: {stripped!r}")
            ok = False
            continue
        key, value = m.group(1), m.group(2).strip()
        if key not in ALL_KEYS:
            err(lineno, f"unknown key {key!r}")
            ok = False
            continue
        if key in values:
            err(lineno, f"duplicate key {key!r}")
            ok = False
            continue
        values[key] = (lineno, value)
        last_key = key

    for key in REQUIRED_KEYS:
        if key not in values or values[key][1].lower() in NULL_VALUES:
            err(block.line, f"missing required key {key!r}")
            ok = False
    if not ok:
        return None

    def get(key: str) -> str | None:
        if key not in values:
            return None
        v = values[key][1]
        return None if v.lower() in NULL_VALUES else v

    def line_of(key: str) -> int:
        return values[key][0] if key in values else block.line

    fact_id = get("id")
    if not ID_RE.match(fact_id):
        err(line_of("id"), f"invalid id {fact_id!r} (lowercase dotted key, optional @YYYY-MM-DD)")
        ok = False
    subject = get("subject")
    if not SUBJECT_RE.match(subject):
        err(line_of("subject"), f"invalid subject {subject!r} (lowercase dotted key)")
        ok = False
    status = get("status").lower()
    if status not in STATUSES:
        err(line_of("status"), f"invalid status {status!r}, expected one of {STATUSES}")
        ok = False
    authority = get("authority")
    if authority is not None:
        authority = authority.lower()
        if authority not in AUTHORITY_RANK:
            err(line_of("authority"), f"invalid authority {authority!r}, expected one of {tuple(AUTHORITY_RANK)}")
            ok = False
    confidence = get("confidence")
    if confidence is not None:
        confidence = confidence.lower()
        if confidence not in CONFIDENCES:
            err(line_of("confidence"), f"invalid confidence {confidence!r}, expected one of {CONFIDENCES}")
            ok = False
    origin = get("origin")
    if origin is not None:
        origin = origin.lower()
        if origin not in ORIGINS:
            err(line_of("origin"), f"invalid origin {origin!r}, expected one of {ORIGINS}")
            ok = False
    trust = get("trust")
    if trust is not None:
        trust = trust.lower()
        if trust not in TRUSTS:
            err(line_of("trust"), f"invalid trust {trust!r}, expected one of {TRUSTS}")
            ok = False
    scope = (get("scope") or "org").lower()
    if not SCOPE_RE.match(scope):
        err(line_of("scope"), f"invalid scope {scope!r} (e.g. org, tenant:acme)")
        ok = False

    relation: dict[str, str | None] = {}
    for key, rx, hint in (
        ("entity", REF_RE, "kind:slug, e.g. person:yuki-tanaka"),
        ("predicate", PREDICATE_RE, "lowercase word, e.g. holds-role"),
        ("object_ref", REF_RE, "kind:slug, e.g. role:head-of-engineering"),
    ):
        v = get(key)
        if v is not None:
            v = v.lower()
            if not rx.match(v):
                err(line_of(key), f"invalid {key} {v!r} ({hint})")
                ok = False
        relation[key] = v

    conflict_with = get("conflict_with")
    if conflict_with is not None:
        ids = [x.strip() for x in conflict_with.split(",") if x.strip()]
        bad = [x for x in ids if not ID_RE.match(x)]
        if bad or not ids:
            err(line_of("conflict_with"), f"invalid conflict_with {conflict_with!r} (comma-separated fact ids)")
            ok = False
        conflict_with = ", ".join(ids)
    elif get("note"):
        legacy = LEGACY_CONFLICT_RE.findall(get("note"))
        conflict_with = ", ".join(legacy) or None

    dates: dict[str, date | None] = {}
    for key in ("effective_from", "valid_until", "observed_at"):
        v = get(key)
        if v is None:
            dates[key] = None
            continue
        try:
            dates[key] = _parse_date(v)
        except ValueError as e:
            err(line_of(key), f"{key}: {e}")
            ok = False

    if not ok:
        return None

    return Fact(
        id=fact_id,
        subject=subject,
        claim=get("claim"),
        source=get("source"),
        authority=authority,
        effective_from=dates["effective_from"],
        valid_until=dates["valid_until"],
        observed_at=dates["observed_at"],
        confidence=confidence,
        status=status,
        superseded_by=get("superseded_by"),
        scope=scope,
        path=block.path,
        note=get("note"),
        line=block.line,
        conflict_with=conflict_with,
        origin=origin,
        trust=trust,
        **relation,
    )


def parse_file(path: str, text: str) -> tuple[list[Fact], list[ParseError]]:
    facts: list[Fact] = []
    errors: list[ParseError] = []
    for block in _iter_blocks(path, text):
        if block.info == "fact":
            fact = _parse_block(block, errors)
            if fact is not None:
                facts.append(fact)
        elif _looks_like_fact(block):
            errors.append(
                ParseError(path, block.line, f"fact-like block with info string {block.info!r}; use ```fact")
            )
    return facts, errors


def parse_store(files: dict[str, str]) -> tuple[list[Fact], list[ParseError]]:
    facts: list[Fact] = []
    errors: list[ParseError] = []
    for path in sorted(files):
        f, e = parse_file(path, files[path])
        facts.extend(f)
        errors.extend(e)
    return facts, errors


def is_valid_at(fact: Fact, today: date) -> bool:
    if fact.effective_from is not None and today < fact.effective_from:
        return False
    if fact.valid_until is not None and today >= fact.valid_until:
        return False
    return True


def active_facts(facts: list[Fact], today: date) -> list[Fact]:
    return [f for f in facts if f.status == "active" and is_valid_at(f, today)]


def stale_facts(facts: list[Fact], today: date) -> list[Fact]:
    return [f for f in facts if f.status == "active" and not is_valid_at(f, today)]


def _sort_key(f: Fact) -> tuple:
    return (f.effective_from or date.min, f.observed_at or date.min, f.id)


def history(facts: list[Fact], subject: str) -> list[Fact]:
    by_id = {f.id: f for f in facts}
    preds: dict[str, list[Fact]] = {}
    for f in facts:
        if f.superseded_by:
            preds.setdefault(f.superseded_by, []).append(f)
    seen: dict[str, Fact] = {}
    stack = [f for f in facts if f.subject == subject]
    while stack:
        f = stack.pop()
        if f.id in seen:
            continue
        seen[f.id] = f
        if f.superseded_by and f.superseded_by in by_id:
            stack.append(by_id[f.superseded_by])
        stack.extend(preds.get(f.id, []))
    return sorted(seen.values(), key=_sort_key)


def current(facts: list[Fact], subject: str, today: date, scope: str | None = None) -> Fact | None:
    candidates = [
        f
        for f in facts
        if f.subject == subject
        and f.status != "retracted"
        and is_valid_at(f, today)
        and (scope is None or f.scope == scope)
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda f: (f.status == "active", f.authority_rank, *_sort_key(f)))


def _overlaps(a: Fact, b: Fact) -> bool:
    a_start, b_start = a.effective_from or date.min, b.effective_from or date.min
    a_end, b_end = a.valid_until or date.max, b.valid_until or date.max
    return a_start < b_end and b_start < a_end


def validate(facts: list[Fact], today: date) -> list[Issue]:
    issues: list[Issue] = []

    def add(kind: str, severity: str, f: Fact | None, msg: str) -> None:
        issues.append(Issue(kind, severity, f.id if f else None, f.path if f else None, msg))

    by_id: dict[str, Fact] = {}
    by_scoped_id: dict[tuple[str, str], Fact] = {}
    for f in facts:
        prev = by_scoped_id.get((f.scope, f.id))
        if prev is not None:
            add("duplicate_id", "error", f, f"id {f.id!r} (scope {f.scope}) also defined in {prev.path}:{prev.line}")
        else:
            by_scoped_id[(f.scope, f.id)] = f
            by_id.setdefault(f.id, f)

    for f in facts:
        missing = [k for k in PROVENANCE_KEYS if getattr(f, k) is None]
        if missing:
            add("missing_provenance", "error", f, f"missing {', '.join(missing)}")

        if f.status == "superseded":
            if not f.superseded_by:
                add("missing_superseded_by", "error", f, "status superseded but superseded_by is empty")
            if f.valid_until is None:
                add("inconsistent_status", "warning", f, "superseded fact has no valid_until")
        elif f.status == "active" and f.superseded_by:
            add("inconsistent_status", "error", f, f"active fact names superseded_by {f.superseded_by!r}")

        if f.superseded_by:
            succ = by_scoped_id.get((f.scope, f.superseded_by)) or by_id.get(f.superseded_by)
            if succ is None:
                add("dangling_superseded_by", "error", f, f"superseded_by {f.superseded_by!r} not found")
            elif succ.id == f.id:
                add("dangling_superseded_by", "error", f, "fact supersedes itself")
            else:
                if succ.authority_rank < f.authority_rank:
                    add(
                        "authority_inversion",
                        "error",
                        f,
                        f"superseded by lower-authority {succ.id!r} ({succ.authority} < {f.authority})",
                    )
                if f.status != "retracted" and f.valid_until and succ.effective_from and f.valid_until != succ.effective_from:
                    add(
                        "supersession_gap",
                        "warning",
                        f,
                        f"valid_until {f.valid_until} != successor effective_from {succ.effective_from}",
                    )

        for cid in f.conflict_ids:
            if cid not in by_id:
                add("dangling_conflict_with", "warning", f, f"conflict_with {cid!r} not found")

        if f.status == "active" and f.valid_until is not None and f.valid_until <= today:
            add("expired_active", "error", f, f"still active but expired on {f.valid_until} (today {today})")

        if f.effective_from and f.valid_until and f.valid_until <= f.effective_from:
            add("inconsistent_status", "error", f, "valid_until is not after effective_from")

    def successor(f: Fact) -> Fact | None:
        if not f.superseded_by:
            return None
        return by_scoped_id.get((f.scope, f.superseded_by)) or by_id.get(f.superseded_by)

    for f in facts:
        seen = {id(f)}
        cur = successor(f)
        while cur is not None and id(cur) not in seen:
            seen.add(id(cur))
            cur = successor(cur)
        if cur is f and len(seen) > 1:
            add("supersession_cycle", "error", f, "superseded_by chain loops back to this fact; the subject has no current value")

    groups: dict[tuple[str, str], list[Fact]] = {}
    for f in facts:
        if f.status == "active":
            groups.setdefault((f.subject, f.scope), []).append(f)
    for (subject, scope), group in groups.items():
        group = sorted(group, key=_sort_key)
        for i, a in enumerate(group):
            for b in group[i + 1 :]:
                if _overlaps(a, b):
                    flagged = b.id in a.conflict_ids or a.id in b.conflict_ids
                    add(
                        "flagged_conflict" if flagged else "conflicting_active",
                        "warning" if flagged else "error",
                        b,
                        f"active facts {a.id!r} and {b.id!r} share subject {subject!r} (scope {scope}) "
                        "with overlapping validity",
                    )

    return issues


def _fmt(d: date | None) -> str:
    return d.isoformat() if d else "open"


def render_fact(f: Fact) -> str:
    lines = [
        "```fact",
        f"id: {f.id}",
        f"subject: {f.subject}",
        f"claim: {f.claim}",
        f"source: {f.source or 'none'}",
        f"authority: {f.authority or 'none'}",
        f"effective_from: {f.effective_from.isoformat() if f.effective_from else 'none'}",
        f"valid_until: {_fmt(f.valid_until)}",
        f"observed_at: {f.observed_at.isoformat() if f.observed_at else 'none'}",
        f"confidence: {f.confidence or 'none'}",
        f"status: {f.status}",
        f"superseded_by: {f.superseded_by or 'none'}",
        *([f"conflict_with: {f.conflict_with}"] if f.conflict_with else []),
        f"scope: {f.scope}",
    ]
    for key in RELATION_KEYS + ("origin", "trust"):
        if getattr(f, key):
            lines.append(f"{key}: {getattr(f, key)}")
    if f.note:
        lines.append(f"note: {f.note}")
    lines.append("```")
    return "\n".join(lines)


def supersede(old: Fact, new: Fact) -> Fact:
    return replace(old, status="superseded", valid_until=new.effective_from, superseded_by=new.id)


def explain_history(facts: list[Fact], subject: str) -> str:
    out = []
    for f in history(facts, subject):
        span = f"{_fmt(f.effective_from) if f.effective_from else '?'} -> {_fmt(f.valid_until)}"
        out.append(f"[{f.status}] {span}: {f.claim} (source: {f.source}, {f.authority})")
    return "\n".join(out)
