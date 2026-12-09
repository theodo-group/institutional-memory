"""Server-side memory prefetch: pick the facts worth preloading into turn 1 so the agent needn't
spend tool round-trips reading memory before it can answer."""

from __future__ import annotations

import re
from datetime import date

import memory_facts

STOPWORDS = frozenset(
    "the and for are was were what who whom whose when where which how why does did can could should would "
    "will with this that these those from have has had our your you its not but any all about into onto "
    "need needs get got new just been being their them they there then than also very more most some "
    "tell please give make want like know".split()
)
MAX_CLAIM_CHARS = 220


def tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9][a-z0-9_-]{2,}", text.lower()) if t not in STOPWORDS}


def _stem(t: str) -> str:
    return t[:-1] if t.endswith("s") and len(t) > 3 else t


def select_facts(files_by_scope: dict[str, dict[str, str]], question: str, today: date,
                 cap_chars: int = 3000) -> tuple[list[tuple[str, memory_facts.Fact]], int]:
    """Return (selected [(scope, fact)], total active facts). Relevance = keyword overlap with
    subject/claim/entity; every current policy-authority fact is a candidate too."""
    q = {_stem(t) for t in tokens(question)}
    scored: list[tuple[float, str, memory_facts.Fact]] = []
    total = 0
    for scope, files in files_by_scope.items():
        facts, _ = memory_facts.parse_store(files)
        for f in memory_facts.active_facts(facts, today):
            total += 1
            hay = {_stem(t) for t in tokens(" ".join(filter(None, (f.subject.replace(".", " "), f.claim, f.entity or ""))))}
            overlap = len(q & hay)
            score = overlap + (0.5 if f.authority == "policy" else 0) + (0.25 if scope != "org" else 0)
            if overlap or f.authority == "policy":
                scored.append((score, scope, f))
    scored.sort(key=lambda x: (-x[0], x[2].subject))
    picked: list[tuple[str, memory_facts.Fact]] = []
    used = 0
    for _, scope, f in scored:
        cost = len(f.claim[:MAX_CLAIM_CHARS]) + len(f.subject) + len(f.path) + 40
        if used + cost > cap_chars:
            continue
        picked.append((scope, f))
        used += cost
    return picked, total


def render_prefetch(picked: list[tuple[str, memory_facts.Fact]], total: int, today: date) -> str:
    if not picked:
        return (f"Memory preloaded (as of {today.isoformat()}): no stored fact matched this question "
                f"({total} active facts). Read INDEX.md in each mount as usual.")
    rows = ["| scope | path | subject | claim | authority | since |", "|---|---|---|---|---|---|"]
    for scope, f in picked:
        claim = f.claim.replace("|", "/").replace("\n", " ")[:MAX_CLAIM_CHARS]
        since = f.effective_from.isoformat() if f.effective_from else ""
        rows.append(f"| {scope} | {f.path} | {f.subject} | {claim} | {f.authority or ''} | {since} |")
    return (f"Memory preloaded (as of {today.isoformat()}): {len(picked)} of {total} active facts, selected by relevance. "
            "Use them directly; open memory files only for detail or to write. Absence from this table does not "
            "mean the fact is not stored.\n" + "\n".join(rows))
