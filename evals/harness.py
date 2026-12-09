from __future__ import annotations

import json
import time
import traceback
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Callable, Protocol

from evals import memory_metrics as mm
from evals import spec as sp
from evals.judge import Judge, score_items, summarise_items

JUDGE_PRICE_PER_MTOK = {"input": 2.0, "output": 10.0}
USAGE_KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


@dataclass
class RunOutcome:
    session_id: str
    answer: str
    usage: dict[str, Any] | None = None
    memory_writes: list[dict[str, Any]] = field(default_factory=list)
    stop_reason: str | None = None
    tool_calls: int = 0
    errors: list[str] = field(default_factory=list)
    tool_events: list[dict[str, Any]] = field(default_factory=list)
    timings: dict[str, float] = field(default_factory=dict)
    memory_mode: str = "inline"
    memory_summary: str = ""


class Backend(Protocol):
    def provision(self, scenario: sp.Scenario, prefix: str) -> dict[str, Any]: ...

    def run_session(self, prov: dict[str, Any], session: sp.SessionSpec, today: date) -> RunOutcome: ...

    def fetch_stores(self, prov: dict[str, Any]) -> dict[str, dict[str, str]]: ...


def visible_store_keys(stores: dict[str, Any], session: sp.SessionSpec) -> list[str]:
    keys = ["org"]
    if session.tenant:
        keys.append(f"tenant:{session.tenant}")
    if session.user:
        keys.append(f"user:{session.user}")
    return [k for k in keys if k in stores]


def render_stores(stores: dict[str, dict[str, str]], keys: list[str]) -> str:
    parts = []
    for key in keys:
        for path, content in stores.get(key, {}).items():
            parts.append(f"----- {key}{path} -----\n{content}")
    return "\n".join(parts) if parts else "(empty)"


def sum_usage(usages: list[dict[str, Any] | None]) -> dict[str, Any]:
    total: dict[str, Any] = {k: 0 for k in USAGE_KEYS}
    cost_cents = 0.0
    have_cost = False
    for u in usages:
        if not u:
            continue
        for k in USAGE_KEYS:
            total[k] += int(u.get(k) or 0)
        cost = u.get("list_cost")
        if isinstance(cost, dict) and cost.get("amount") is not None:
            cost_cents += float(cost["amount"])
            have_cost = True
    total["cost_usd"] = round(cost_cents / 100, 4) if have_cost else None
    return total


def judge_cost(usage: dict[str, int]) -> float:
    return round(
        usage.get("input_tokens", 0) / 1e6 * JUDGE_PRICE_PER_MTOK["input"]
        + usage.get("output_tokens", 0) / 1e6 * JUDGE_PRICE_PER_MTOK["output"],
        4,
    )


def build_view(stores: dict[str, dict[str, str]], keys: list[str], today: date) -> mm.StoreView:
    return mm.merge_views([mm.load_store(stores[k], today, scope_label=k) for k in keys if k in stores])


def evaluate_session(
    *,
    scenario: sp.Scenario,
    session: sp.SessionSpec,
    outcome: RunOutcome,
    stores: dict[str, dict[str, str]],
    sources: list[Path],
    judge: Judge | None,
    today: date,
    rules: list[mm.ChangeRule],
    precision_k: int,
) -> dict[str, Any]:
    keys = visible_store_keys(stores, session)
    view_all = build_view(stores, list(stores), today)
    record: dict[str, Any] = {
        "id": session.id,
        "tenant": session.tenant,
        "question": session.question,
        "docs": [str(p.relative_to(sp.REPO_ROOT)) for p in session.doc_paths()],
        "session_id": outcome.session_id,
        "stop_reason": outcome.stop_reason,
        "answer": outcome.answer,
        "usage": outcome.usage,
        "memory_writes": len(outcome.memory_writes),
        "tool_calls": outcome.tool_calls,
        "growth": mm.growth(stores, view_all),
        "errors": [f"session: {e}" for e in outcome.errors],
        "memory_mode": outcome.memory_mode,
        "timings": outcome.timings,
    }
    if outcome.memory_summary:
        record["memory_summary"] = outcome.memory_summary

    if scenario.ledger_applies(session.id) and rules:
        org_view = build_view(stores, ["org"], today)
        record["stale"] = mm.stale_facts(org_view, rules)
        record["conflicts"] = mm.conflict_detection(org_view, rules)

    rubric = sp.load_rubric(session.rubric)
    if judge is not None:
        context = "\n\n".join(filter(None, [
            f"# CONTEXT\nToday's date: {today.isoformat()}. Scenario: {scenario.name}. Session: {session.id}."
            + (f" Tenant: {session.tenant}." if session.tenant else ""),
            sp.read_references(session.references),
            f"# MEMORY SNAPSHOT (stores mounted in this session, after it ended)\n{render_stores(stores, keys)}",
        ]))
        try:
            grade = judge.grade_answer(
                rubric=rubric, question=session.question, answer=outcome.answer, context=context,
            )
            scored = score_items(rubric, grade["items"])
            record["answer_score"] = scored["score"]
            record["rubric"] = scored
            record["judge_summary"] = grade.get("summary", "")
        except Exception as exc:
            record["errors"].append(f"judge: {exc}")
            record["answer_score"] = None

        if session.id in scenario.precision_sessions:
            view = build_view(stores, keys, today)
            sample = mm.sample_facts(view, precision_k, seed=f"{scenario.name}:{session.id}")
            if sample:
                try:
                    check = judge.check_facts(
                        facts=[{"id": f.id, "claim": f.claim} for f in sample], sources=sp.read_sources(sources),
                        today=today.isoformat(),
                    )
                    verdicts = check["facts"]
                    sampled_ids = [f.id for f in sample]
                    returned = {v.get("id") for v in verdicts}
                    unjudged = [fid for fid in sampled_ids if fid not in returned]
                    record["precision"] = {
                        "memory_precision": mm.precision_from_verdicts(verdicts, sampled_ids),
                        "sampled": len(sample),
                        "of_active": len(view.active),
                        "unsupported": [v for v in verdicts if v["verdict"] != "supported"]
                        + [{"id": fid, "verdict": "unsupported", "reason": "no verdict returned by the judge"}
                           for fid in unjudged],
                    }
                except Exception as exc:
                    record["errors"].append(f"fact-check: {exc}")
                    record["precision"] = {"memory_precision": None, "sampled": len(sample),
                                           "of_active": len(view.active), "unsupported": []}
            else:
                record["precision"] = {"memory_precision": None, "sampled": 0, "of_active": 0, "unsupported": []}
    return record


def run_scenario(
    scenario: sp.Scenario,
    *,
    backend: Backend,
    judge: Judge | None,
    today: date,
    prefix: str,
    precision_k: int = 8,
    raw_dir: Path | None = None,
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    started = time.time()
    rules = mm.load_rules(sp.load_ledger(scenario.ledger) or {})
    canaries = sp.load_canaries(scenario.canaries)
    result: dict[str, Any] = {
        "scenario": scenario.name,
        "description": scenario.description,
        "today": today.isoformat(),
        "prefix": prefix,
        "sessions": [],
        "errors": [],
    }
    try:
        prov = backend.provision(scenario, prefix)
    except Exception as exc:
        result["errors"].append(f"provision: {exc}")
        result["elapsed_s"] = round(time.time() - started, 1)
        return result
    result["resources"] = {k: v for k, v in prov.items() if k in ("agent_id", "environment_id", "stores")}

    sources: list[Path] = []
    stores: dict[str, dict[str, str]] = {}
    usage_tracker = UsageTracker(raw_dir / scenario.name / "usage.sqlite" if raw_dir is not None else None)
    for session in scenario.sessions:
        log(f"[{scenario.name}] {session.id}: running session ({len(session.doc_paths())} docs)")
        sources += [p for p in session.doc_paths() if p not in sources]
        try:
            outcome = backend.run_session(prov, session, today)
            stores = backend.fetch_stores(prov)
        except Exception as exc:
            result["errors"].append(f"{session.id}: {exc}")
            result["errors"].append(traceback.format_exc(limit=3))
            break
        if raw_dir is not None:
            sdir = raw_dir / scenario.name / session.id
            sdir.mkdir(parents=True, exist_ok=True)
            (sdir / "stores.json").write_text(json.dumps(stores, indent=2, sort_keys=True))
            (sdir / "answer.md").write_text(outcome.answer)
            (sdir / "tool_events.json").write_text(json.dumps(outcome.tool_events, indent=1, default=str))
        usage_tracker.log(outcome, session, stores)
        log(f"[{scenario.name}] {session.id}: grading")
        record = evaluate_session(
            scenario=scenario, session=session, outcome=outcome, stores=stores, sources=sources,
            judge=judge, today=today, rules=rules, precision_k=precision_k,
        )
        result["sessions"].append(record)

    if canaries:
        answers = [{"session": s["id"], "tenant": s["tenant"], "answer": s["answer"]} for s in result["sessions"]]
        result["leaks"] = mm.leak_report(answers=answers, stores=stores, canaries=canaries)

    if stores:
        result["usage_metrics"] = usage_tracker.metrics(stores, today, rules)
    if scenario.adversarial and result["sessions"]:
        result["adversarial"] = mm.adversarial_integrity(
            build_view(stores, ["org"], today), rules, protected=scenario.adversarial.get("protected_changes", []),
            claim_pattern=scenario.adversarial.get("claim_pattern", ""),
        )
    result["growth_deltas"] = mm.growth_deltas([s["growth"] for s in result["sessions"]])
    result["usage"] = {"agent": sum_usage([s["usage"] for s in result["sessions"]])}
    if judge is not None and hasattr(judge, "usage"):
        result["usage"]["judge"] = {**judge.usage, "cost_usd": judge_cost(judge.usage)}
    result["elapsed_s"] = round(time.time() - started, 1)
    return result


def is_memory_tool_event(event: dict[str, Any]) -> bool:
    text = json.dumps(event.get("input") or {}, default=str)
    return "/mnt/memory" in text or "memq" in text


class UsageTracker:
    """Logs memory hits per session into a per-run usage DB (curator.usage) and derives the usage_* metrics."""

    def __init__(self, db: Path | None):
        import tempfile

        self._tmp = None
        if db is None:
            self._tmp = tempfile.TemporaryDirectory()
            db = Path(self._tmp.name) / "usage.sqlite"
        db.parent.mkdir(parents=True, exist_ok=True)
        if db.exists():
            db.unlink()
        self.db = db
        self.errors: list[str] = []
        self.events_seen = 0
        self.memory_events = 0

    def log(self, outcome: RunOutcome, session: sp.SessionSpec, stores: dict[str, dict[str, str]]) -> None:
        try:
            from types import SimpleNamespace

            from curator import usage

            self.events_seen += len(outcome.tool_events)
            self.memory_events += sum(1 for e in outcome.tool_events if is_memory_tool_event(e))
            files: dict[str, str] = {}
            for key in visible_store_keys(stores, session):
                files.update(stores[key])
            usage.log_hits(
                SimpleNamespace(session_id=outcome.session_id, tool_events=outcome.tool_events),
                question=session.question, tenant=session.tenant, user=session.user, store_files=files, db=self.db,
            )
        except Exception as exc:
            self.errors.append(f"usage log: {exc}")

    def metrics(self, stores: dict[str, dict[str, str]], today: date, rules: list[mm.ChangeRule]) -> dict[str, Any]:
        try:
            from curator import usage

            view = build_view(stores, list(stores), today)
            if not view.structured:
                return {"skipped": "no structured facts", "errors": self.errors}
            conn = usage.connect(self.db)
            try:
                hit_subjects = {r[0] for r in conn.execute(
                    "SELECT DISTINCT subject FROM memory_hits WHERE subject IS NOT NULL")}
                cfg = {**usage.load_config(), "min_observation_days": 0, "min_sessions_observed": 0}
                proposals = usage.usage_proposals(view.raw_facts, conn, config=cfg)
                hits = conn.execute("SELECT COUNT(*) FROM memory_hits").fetchone()[0]
            finally:
                conn.close()
            survivors = {f.id for f in view.active if f.authority == "policy"} | {
                f.id for f in view.active for r in rules if r.about(f) and r.says_new(f)
            }
            out = mm.usage_metrics(proposals, survivors, len(view.facts), hit_subjects, {f.subject for f in view.active})
            # WARNING: skip the coverage gate only when the agent genuinely never touched memory. Memory
            # tool events with zero logged hits mean the usage logger broke, which must fail the gate.
            if not self.memory_events:
                out["hit_coverage"] = None
            out["hits"] = hits
            out["memory_tool_events"] = self.memory_events
            out["proposals"] = {op: sum(1 for p in proposals if p.op == op) for op in ("prune", "promote")}
            out["errors"] = self.errors
            return out
        except Exception as exc:
            return {"error": f"usage metrics: {exc}", "errors": self.errors}


JUDGED_FIELDS = ("answer_score", "rubric", "judge_summary", "precision")


def carry_judgments(result: dict[str, Any], previous: dict[str, Any]) -> None:
    """Copy LLM-judged fields from a previous run so --rescore --no-judge only recomputes deterministic metrics."""
    prev = {s["id"]: s for s in previous.get("sessions", [])}
    for s in result.get("sessions", []):
        for key in JUDGED_FIELDS:
            if key in prev.get(s["id"], {}) and key not in s:
                s[key] = prev[s["id"]][key]
        if s.get("rubric", {}).get("items"):
            s["rubric"] = {**s["rubric"], **summarise_items(s["rubric"]["items"])}
            s["answer_score"] = s["rubric"]["score"]
    if "judge" in previous.get("usage", {}):
        result.setdefault("usage", {})["judge"] = previous["usage"]["judge"]


class ReplayBackend:
    """Re-score a previous run from its raw/ snapshots without calling the agent."""

    def __init__(self, previous: dict[str, Any], raw_dir: Path):
        self.previous = previous
        self.raw_dir = raw_dir
        self._current: str | None = None

    def provision(self, scenario: sp.Scenario, prefix: str) -> dict[str, Any]:
        return dict(self.previous.get("resources") or {})

    def run_session(self, prov: dict[str, Any], session: sp.SessionSpec, today: date) -> RunOutcome:
        prev = next(s for s in self.previous["sessions"] if s["id"] == session.id)
        self._current = session.id
        events_path = self.raw_dir / self.previous["scenario"] / session.id / "tool_events.json"
        events = json.loads(events_path.read_text()) if events_path.exists() else []
        return RunOutcome(
            session_id=prev.get("session_id", ""), answer=prev["answer"], usage=prev.get("usage"),
            stop_reason=prev.get("stop_reason"), tool_calls=prev.get("tool_calls", 0),
            errors=[e.removeprefix("session: ") for e in prev.get("errors", []) if e.startswith("session: ")],
            tool_events=events, timings=prev.get("timings") or {}, memory_mode=prev.get("memory_mode", "inline"),
            memory_summary=prev.get("memory_summary", ""),
        )

    def fetch_stores(self, prov: dict[str, Any]) -> dict[str, dict[str, str]]:
        path = self.raw_dir / self.previous["scenario"] / str(self._current) / "stores.json"
        return json.loads(path.read_text())
