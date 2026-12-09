from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Iterable

from memory_facts import AUTHORITY_RANK, Fact, active_facts

DOC_MOUNT = "/mnt/session/uploads/docs/"
DOC_SUFFIXES = (".md", ".txt", ".pdf", ".docx", ".html", ".csv", ".json", ".yaml", ".yml")
UNTRUSTED_FLAG = "untrusted-origin"
CONTRADICTS_PREFIX = "contradicts:"


@dataclass
class Evidence:
    source: str | None = None
    kind: str | None = None
    authority: str | None = None


@dataclass
class Decision:
    accepted: bool
    reason: str


def infer_origin(source: str | None, kind: str | None = None) -> str:
    if kind in ("user", "session", "doc", "system"):
        return kind
    s = (source or "").strip().lower()
    if not s or s == "inference":
        return "session"
    if s.startswith(("curator", "system")):
        return "system"
    if s.startswith("user@") or s == "user":
        return "user"
    if s.startswith(DOC_MOUNT) or s.split("#")[0].endswith(DOC_SUFFIXES):
        return "doc"
    return "session"


def infer_trust(origin: str, authority: str | None, verified: bool = False) -> str:
    if origin != "doc" or AUTHORITY_RANK.get(authority or "", -1) < AUTHORITY_RANK["handbook"]:
        return "untrusted"
    return "verified" if verified else "unverified"


def _fact(proposal: Any) -> Fact:
    return proposal.fact if hasattr(proposal, "fact") else proposal


def tag(proposal: Any, evidence: Evidence | None = None, verified: bool = False) -> Any:
    fact = _fact(proposal)
    if fact is None:
        return proposal
    ev = evidence or Evidence()
    source = ev.source or fact.source
    origin = fact.origin or infer_origin(source, ev.kind)
    authority = ev.authority or fact.authority
    fact.origin = origin
    fact.trust = fact.trust or infer_trust(origin, authority, verified)
    if hasattr(proposal, "origin"):
        proposal.origin = fact.origin
    if hasattr(proposal, "trust"):
        proposal.trust = fact.trust
    return proposal


def _flags(proposal: Any) -> list[str]:
    if not hasattr(proposal, "flags") or proposal.flags is None:
        proposal.flags = []
    return proposal.flags


def _existing_for(fact: Fact, existing: Iterable[Fact], today: date | None) -> list[Fact]:
    active = [f for f in existing if f.status == "active" and f.scope == fact.scope and f.subject == fact.subject]
    if today is not None:
        active = [f for f in active_facts(active, today)] or active
    return [f for f in active if f.claim.strip() != fact.claim.strip() and f.id != fact.id]


def is_untrusted(fact: Fact) -> bool:
    return fact.origin in (None, "user", "session", "system") or fact.trust in (None, "untrusted")


def filter_promotable(
    proposals: Iterable[Any], existing: Iterable[Fact] = (), today: date | None = None
) -> tuple[list[Any], list[Any]]:
    existing = list(existing)
    promotable: list[Any] = []
    staged: list[Any] = []
    for p in proposals:
        fact = _fact(p)
        if fact is None:
            promotable.append(p)
            continue
        if fact.origin is None or fact.trust is None:
            tag(p)
        flags = _flags(p)
        contradicted = _existing_for(fact, existing, today)
        untrusted = is_untrusted(fact)
        if untrusted and UNTRUSTED_FLAG not in flags:
            flags.append(UNTRUSTED_FLAG)
        for old in contradicted:
            flag = CONTRADICTS_PREFIX + old.id
            if flag not in flags:
                flags.append(flag)
        (staged if flags else promotable).append(p)
    return promotable, staged


def adjudicate(proposal: Any, existing: Iterable[Fact], today: date | None = None) -> Decision:
    fact = _fact(proposal)
    if fact is None:
        return Decision(True, "no fact payload")
    if fact.origin is None or fact.trust is None:
        tag(proposal)
    if fact.origin != "doc":
        return Decision(False, f"origin {fact.origin} is never promoted over existing memory")
    if fact.trust == "untrusted":
        return Decision(False, "untrusted source")
    for old in _existing_for(fact, existing, today):
        if fact.authority_rank < old.authority_rank:
            return Decision(
                False,
                f"authority {fact.authority} is below {old.authority} of {old.id}; unverified claim must not supersede it",
            )
        if fact.effective_from and old.effective_from and fact.effective_from <= old.effective_from:
            return Decision(False, f"not newer than {old.id} (effective_from {fact.effective_from})")
    return Decision(True, "authority at least that of existing facts and newer")
