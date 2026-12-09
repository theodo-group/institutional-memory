from __future__ import annotations

from copy import deepcopy
from typing import Any

MAX_LOSS = 0.25
MIN_SESSIONS = 5
MIN_DAYS = 14


def _p(id: str, op: str, phase: str, subject: str, status: str, origin: str, trust: str | None, *,
       flags: list[str] | None = None, score: float | None = None, reason: str = "",
       rationale: str = "", replaces: list[str] | None = None) -> dict[str, Any]:
    return {
        "id": id, "op": op, "phase": phase, "subject": subject, "status": status, "origin": origin,
        "trust": trust, "flags": flags or [], "score": score, "reason": reason, "rationale": rationale,
        "replaces": replaces or [], "target_path": "/org/facts.md",
    }


PROPOSALS: list[dict[str, Any]] = [
    _p("light-merge-prod-access-1a2b3c4d", "merge", "light", "prod-access", "applied", "doc", "high",
       flags=["exact-duplicate"], rationale="Byte-identical copies of the prod-access rule in two files."),
    _p("light-supersede-oncall-rotation-5e6f7a8b", "supersede", "light", "oncall-rotation", "applied", "doc", "high",
       replaces=["oncall-rotation-v1"], rationale="Handbook 2026-11 replaces the weekly rotation with a follow-the-sun one."),
    _p("light-add-vpn-token-9c0d1e2f", "add", "light", "vpn-token", "accepted", "session", "medium",
       rationale="User stated the VPN token now expires after 8 hours."),
    _p("light-add-wifi-guest-3a4b5c6d", "add", "light", "wifi-guest", "staged", "session", None,
       flags=["untrusted-origin"], rationale="Said in chat by an unverified user."),
    _p("light-retract-old-escalation-7e8f9a0b", "retract", "light", "escalation-path", "staged", "session", None,
       flags=["untrusted-origin", "needs-review", "contradicts:escalation-path-v2"],
       rationale="LLM believes the escalation path is obsolete.", replaces=["escalation-path-v2"]),
    _p("light-supersede-budget-1c2d3e4f", "supersede", "light", "budget-approval", "rejected", "session", "low",
       flags=["untrusted-origin"], replaces=["budget-approval-v1"],
       reason="provenance: supersede needs doc origin and trust above low",
       rationale="Chat message claims the approval limit is now 50k."),
    _p("light-add-sox-5a6b7c8d", "add", "light", "sox-retention", "rejected", "doc", "high",
       flags=["contradicts:sox-retention-v1"], reason="contradicts an active fact; propose a supersede instead",
       rationale="Handbook mentions 5 year retention."),
    _p("rem-summary-prod-access-2b3c4d5e", "summary", "rem", "prod-access", "applied", "rem", "medium",
       rationale="Theme: prod access needs manager approval, a ticket, and 24h expiry."),
    _p("rem-summary-oncall-6f7a8b9c", "summary", "rem", "oncall", "staged", "rem", "medium",
       rationale="Theme: rotation changed in November; pager tool is PagerDuty."),
    _p("deep-promote-prod-access-0d1e2f3a", "promote", "deep", "prod-access", "staged", "usage", "medium",
       score=0.82, flags=["needs-review"], reason="frequently used across distinct queries"),
    _p("deep-promote-vpn-4b5c6d7e", "promote", "deep", "vpn-setup", "accepted", "usage", "medium",
       score=0.71, reason="frequently used across distinct queries"),
    _p("deep-prune-lunch-menu-8f9a0b1c", "prune", "deep", "lunch-menu", "applied", "usage", "low",
       score=0.04, reason="low usage score; status transition only"),
    _p("deep-prune-old-vpn-2d3e4f5a", "prune", "deep", "vpn-legacy", "staged", "usage", "low",
       score=0.09, reason="low usage score; status transition only"),
]

GUARD: dict[str, Any] = {
    "ok": False,
    "max_loss": MAX_LOSS,
    "lost": 2,
    "total": 24,
    "loss": 2 / 24,
    "violations": [
        "source reference(s) dropped: ['handbook/vpn-legacy.md']",
        "fact 'oncall-rotation-v1' rewritten in place (immutable fields changed: ['object'])",
        "1 fact(s) deleted outright (facts are never deleted): ['lunch-menu-v1']",
    ],
    "fallback_used": True,
    "fallback_ids": ["light-supersede-oncall-rotation-5e6f7a8b"],
    "facts_before": 24,
    "facts_after": 26,
    "errors_before": 1,
    "errors_after": 0,
}

SNAPSHOTS: list[dict[str, Any]] = [
    {"store_id": "memstore_org_demo", "store": "uicur-org", "path": "snapshots/memstore_org_demo/20261209T101500Z-curator-run3.json",
     "label": "curator-20261209T101500Z-a1b2c3", "created_at": "2026-12-09T10:15:00Z", "files": 6},
    {"store_id": "memstore_org_demo", "store": "uicur-org", "path": "snapshots/memstore_org_demo/20261202T090000Z-curator-run2.json",
     "label": "curator-20261202T090000Z-d4e5f6", "created_at": "2026-12-02T09:00:00Z", "files": 5},
    {"store_id": "memstore_tenant_demo", "store": "uicur-tenant-acme", "path": "snapshots/memstore_tenant_demo/20261205T120000Z-curator.json",
     "label": "curator-20261205T120000Z-0a9b8c", "created_at": "2026-12-05T12:00:00Z", "files": 3},
]

RESTORE_PLAN: dict[str, list[str]] = {
    "create": ["/org/archive.md"],
    "update": ["/org/facts.md", "/org/themes.md", "/org/index.md"],
    "delete": ["/org/proposals-notes.md", "/org/tmp.md"],
}

USAGE: dict[str, Any] = {
    "observation": {"sessions": 3, "days": 9.0, "min_sessions": MIN_SESSIONS, "min_days": MIN_DAYS},
    "ready": False,
    "top": [
        {"fact_id": "prod-access-v2", "subject": "prod-access", "score": 0.82, "hits": 9, "queries": 4},
        {"fact_id": "vpn-setup-v1", "subject": "vpn-setup", "score": 0.71, "hits": 6, "queries": 3},
        {"fact_id": "oncall-rotation-v2", "subject": "oncall-rotation", "score": 0.55, "hits": 4, "queries": 2},
        {"fact_id": "expense-limit-v1", "subject": "expense-limit", "score": 0.31, "hits": 2, "queries": 1},
        {"fact_id": "lunch-menu-v1", "subject": "lunch-menu", "score": 0.04, "hits": 0, "queries": 0},
    ],
    "candidates": [
        {"op": "promote", "fact_id": "prod-access-v2", "subject": "prod-access", "score": 0.82},
        {"op": "promote", "fact_id": "vpn-setup-v1", "subject": "vpn-setup", "score": 0.71},
        {"op": "prune", "fact_id": "lunch-menu-v1", "subject": "lunch-menu", "score": 0.04},
        {"op": "prune", "fact_id": "vpn-legacy-v1", "subject": "vpn-legacy", "score": 0.09},
    ],
}

SUMMARIES: list[dict[str, Any]] = [
    {"entity": "prod-access", "facts": 5, "status": "applied",
     "theme": "Read-only prod access needs manager approval and a ticket; grants expire after 24 hours.",
     "tags": ["policy", "access"]},
    {"entity": "oncall", "facts": 4, "status": "staged",
     "theme": "Follow-the-sun rotation since November 2026; PagerDuty is the pager of record.",
     "tags": ["ops", "rotation"]},
    {"entity": "vpn", "facts": 3, "status": "staged",
     "theme": "Tokens expire after 8 hours; legacy VPN is retired.", "tags": ["network"]},
]

SPEC_PHASES = [
    {"id": "light", "title": "Light", "mode": "read-only", "detail": "Dedupe and candidate extraction. Target mounted read_only."},
    {"id": "rem", "title": "REM", "mode": "read-only", "detail": "Per-entity theme summaries. Target mounted read_only."},
    {"id": "deep", "title": "Deep", "mode": "write", "detail": "Python only: guard, snapshot, apply accepted proposals."},
]


def bundle() -> dict[str, Any]:
    return deepcopy({
        "source": "fixture", "run_id": "20261209T101500Z-a1b2c3", "approve": "manual", "dry_run": True,
        "phases": SPEC_PHASES, "proposals": PROPOSALS, "guard": GUARD, "snapshots": SNAPSHOTS,
        "usage": USAGE, "summaries": SUMMARIES,
    })
