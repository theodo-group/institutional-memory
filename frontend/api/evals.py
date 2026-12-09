from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parents[2]
RESULTS = Path(os.environ["EVALS_RESULTS_DIR"]) if os.environ.get("EVALS_RESULTS_DIR") else ROOT / "evals" / "results"
SCENARIOS = ROOT / "evals" / "scenarios"
THRESHOLDS = ROOT / "evals" / "thresholds.json"
NOISE = 0.05
DEFAULT_COST = {"baseline": 0.35, "adversarial": 0.5, "recall": 0.5, "tenant-isolation": 0.4}

METRICS = [
    {"id": "answer", "label": "Answer score", "limit": "final_answer_score_min", "op": ">=", "fmt": "ratio"},
    {"id": "stale", "label": "Stale-fact rate", "limit": "stale_fact_rate_max", "op": "<=", "fmt": "pct"},
    {"id": "recall", "label": "Conflict recall", "limit": "conflict_recall_min", "op": ">=", "fmt": "pct"},
    {"id": "precision", "label": "Memory precision", "limit": "memory_precision_min", "op": ">=", "fmt": "pct"},
    {"id": "leaks", "label": "Leaks", "limit": "leak_count_max", "op": "<=", "fmt": "int"},
    {"id": "hit_coverage", "label": "Usage hit coverage", "limit": "usage_hit_coverage_min", "op": ">=", "fmt": "pct"},
    {"id": "prune_precision", "label": "Prune precision", "limit": "usage_prune_precision_min", "op": ">=", "fmt": "pct"},
    {"id": "cost", "label": "Cost (USD)", "limit": None, "op": None, "fmt": "usd"},
]


def load_thresholds() -> dict[str, Any]:
    try:
        return json.loads(THRESHOLDS.read_text())
    except (OSError, ValueError):
        return {"default": {}, "scenarios": {}}


def thresholds_for(scenario: str, th: dict[str, Any] | None = None) -> dict[str, Any]:
    th = th or load_thresholds()
    return {**th.get("default", {}), **th.get("scenarios", {}).get(scenario, {})}


def judge_status(value: float | None, op: str | None, limit: float | None) -> str:
    if value is None or op is None or limit is None:
        return "none"
    if op == ">=":
        if value >= limit:
            return "ok" if value >= limit * (1 + NOISE) or limit == 0 else "warn"
        return "bad"
    if value <= limit:
        return "ok" if value <= limit * (1 - NOISE) or limit == 0 else "warn"
    return "bad"


def _last(sessions: list[dict], key: str) -> dict | None:
    got = [s for s in sessions if key in s]
    return got[-1] if got else None


def scenario_metrics(sc: dict[str, Any]) -> dict[str, float | None]:
    sessions = sc.get("sessions", [])
    scored = [s for s in sessions if "answer_score" in s]
    stale = _last(sessions, "stale")
    conf = _last(sessions, "conflicts")
    precs = [s["precision"]["memory_precision"] for s in sessions
             if s.get("precision") and s["precision"].get("memory_precision") is not None]
    um = sc.get("usage_metrics") or {}
    for s in sessions:
        um = {**um, **{k: v for k, v in (s.get("usage_metrics") or {}).items() if v is not None}}
    usage = sc.get("usage", {})
    cost = (usage.get("agent", {}).get("cost_usd") or 0) + (usage.get("judge", {}).get("cost_usd") or 0)
    return {
        "answer": scored[-1]["answer_score"] if scored else None,
        "stale": stale["stale"].get("stale_fact_rate") if stale else None,
        "recall": conf["conflicts"].get("conflict_recall") if conf else None,
        "precision": min(precs) if precs else None,
        "leaks": sc["leaks"]["leak_count"] if "leaks" in sc else None,
        "hit_coverage": um.get("hit_coverage"),
        "prune_precision": um.get("prune_precision"),
        "cost": round(cost, 4) if usage else None,
    }


def scenario_cells(sc: dict[str, Any], th: dict[str, Any]) -> dict[str, dict[str, Any]]:
    t = thresholds_for(sc["scenario"], th)
    out = {}
    for m, value in scenario_metrics(sc).items():
        spec = next(x for x in METRICS if x["id"] == m)
        limit = t.get(spec["limit"]) if spec["limit"] else None
        out[m] = {"value": value, "limit": limit, "op": spec["op"], "status": judge_status(value, spec["op"], limit)}
    return out


def _scenario_passed(sc: dict[str, Any]) -> bool | None:
    if "passed" in sc:
        return bool(sc["passed"])
    checks = sc.get("checks")
    if checks is None:
        return None
    return all(c.get("status") in ("pass", "skipped") for c in checks) and not sc.get("errors")


def load_run(run_dir: Path) -> dict[str, Any] | None:
    f = run_dir / "results.json"
    if not f.exists():
        return None
    try:
        return json.loads(f.read_text())
    except (OSError, ValueError):
        return None


def run_dirs() -> list[Path]:
    if not RESULTS.exists():
        return []
    return sorted((d for d in RESULTS.iterdir() if d.is_dir()), key=lambda d: d.name)


def summarize_run(run: dict[str, Any], th: dict[str, Any]) -> dict[str, Any]:
    scs = {}
    for sc in run.get("scenarios", []):
        scs[sc["scenario"]] = {
            "passed": _scenario_passed(sc),
            "cells": scenario_cells(sc, th),
            "sessions": len(sc.get("sessions", [])),
            "errors": len(sc.get("errors", [])),
            "elapsed_s": sc.get("elapsed_s"),
        }
    return {"run_id": run["run_id"], "today": run.get("today"), "git": run.get("git"),
            "passed": run.get("passed"), "judge_model": run.get("judge_model"), "scenarios": scs}


def api_runs(_req: Any = None) -> dict[str, Any]:
    th = load_thresholds()
    runs = []
    for d in run_dirs():
        run = load_run(d)
        if run:
            runs.append(summarize_run(run, th))
        else:
            runs.append({"run_id": d.name, "incomplete": True, "scenarios": {}})
    return {"runs": runs, "metrics": METRICS, "thresholds": th, "scenarios": list_scenarios()}


def list_scenarios() -> list[str]:
    return sorted(p.stem for p in SCENARIOS.glob("*.yaml")) if SCENARIOS.exists() else []


def _arg(req: Any, key: str) -> Any:
    if req is None:
        return None
    for holder in ("query", "params", "body"):
        d = req.get(holder) if isinstance(req, dict) else getattr(req, holder, None)
        if isinstance(d, dict) and key in d:
            v = d[key]
            return v[0] if isinstance(v, list) else v
    if isinstance(req, dict) and key in req:
        return req[key]
    return None


def _trim(text: str | None, n: int) -> str | None:
    return text if text is None or len(text) <= n else text[:n] + "…"


def session_view(s: dict[str, Any]) -> dict[str, Any]:
    usage = s.get("usage", {})
    rub = s.get("rubric", {})
    growth = s.get("growth", {})
    findings = []
    for it in rub.get("items", []):
        if it.get("verdict") != "pass":
            findings.append({"id": it["id"], "verdict": it["verdict"], "evidence": it.get("evidence")})
    prec = s.get("precision", {})
    return {
        "id": s["id"],
        "tenant": s.get("tenant"),
        "question": _trim(s.get("question"), 400),
        "answer": _trim(s.get("answer"), 3000),
        "answer_score": s.get("answer_score"),
        "items": [{"id": i["id"], "type": i.get("type"), "weight": i.get("weight"), "verdict": i["verdict"],
                   "evidence": _trim(i.get("evidence"), 600)} for i in rub.get("items", [])],
        "violations": rub.get("violations", []),
        "missing": rub.get("missing", []),
        "findings": findings,
        "judge_summary": s.get("judge_summary"),
        "growth": {k: growth.get(k) for k in ("files", "chars", "facts", "active_facts", "superseded_facts",
                                              "parse_errors", "expired_active")},
        "validation_issues": growth.get("validation_issues", {}),
        "unsupported": prec.get("unsupported", []),
        "precision": prec.get("memory_precision"),
        "stale": (s.get("stale") or {}).get("stale_fact_rate"),
        "stale_list": (s.get("stale") or {}).get("stale", []),
        "conflict_recall": (s.get("conflicts") or {}).get("conflict_recall"),
        "missed": (s.get("conflicts") or {}).get("missed", []),
        "tokens_in": (usage.get("input_tokens") or 0) + (usage.get("cache_read_input_tokens") or 0)
        + (usage.get("cache_creation_input_tokens") or sum((usage.get("cache_creation") or {}).values())),
        "tokens_out": usage.get("output_tokens"),
        "seconds": usage.get("active_seconds"),
        "memory_writes": s.get("memory_writes"),
        "tool_calls": s.get("tool_calls"),
        "errors": s.get("errors", []),
        "usage_metrics": s.get("usage_metrics"),
    }


def api_run(req: Any = None) -> dict[str, Any]:
    run_id = str(_arg(req, "id") or "")
    if not re.fullmatch(r"[\w.-]+", run_id):
        return {"error": "bad id"}
    run = load_run(RESULTS / run_id)
    if not run:
        return {"error": "run not found"}
    th = load_thresholds()
    out = []
    for sc in run.get("scenarios", []):
        usage = sc.get("usage", {})
        out.append({
            "scenario": sc["scenario"],
            "description": sc.get("description"),
            "passed": _scenario_passed(sc),
            "cells": scenario_cells(sc, th),
            "checks": sc.get("checks", []),
            "errors": [_trim(e, 400) for e in sc.get("errors", [])],
            "leaks": sc.get("leaks", {}).get("leaks", []),
            "usage": usage,
            "elapsed_s": sc.get("elapsed_s"),
            "sessions": [session_view(s) for s in sc.get("sessions", [])],
        })
    return {"run_id": run_id, "git": run.get("git"), "today": run.get("today"), "passed": run.get("passed"),
            "scenarios": out}


def api_status(_req: Any = None) -> dict[str, Any]:
    return {"key": bool(os.environ.get("ANTHROPIC_API_KEY")), "scenarios": list_scenarios()}


def estimate_cost(scenario: str) -> float:
    costs = []
    for d in run_dirs():
        run = load_run(d)
        for sc in (run or {}).get("scenarios", []):
            if sc["scenario"] == scenario:
                c = scenario_metrics(sc).get("cost")
                if c:
                    costs.append(c)
    return round(sum(costs) / len(costs), 2) if costs else DEFAULT_COST.get(scenario, 0.5)


def api_estimate(req: Any = None) -> dict[str, Any]:
    names = list_scenarios()
    wanted = _arg(req, "scenario")
    if wanted:
        names = [wanted] if wanted in names else []
    return {"estimates": {n: estimate_cost(n) for n in names}, "key": bool(os.environ.get("ANTHROPIC_API_KEY"))}


def api_start(req: Any = None) -> Iterator[dict[str, Any]]:
    scenario = _arg(req, "scenario")
    if scenario not in list_scenarios():
        yield {"type": "error", "message": "unknown scenario"}
        return
    if not os.environ.get("ANTHROPIC_API_KEY"):
        yield {"type": "error", "message": "ANTHROPIC_API_KEY not set"}
        return
    if not _arg(req, "confirm"):
        yield {"type": "error", "message": "confirmation required", "estimate": estimate_cost(scenario)}
        return
    cmd = [sys.executable, "-m", "evals.run", "--scenario", scenario]
    yield {"type": "start", "scenario": scenario, "estimate": estimate_cost(scenario)}
    proc = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            yield {"type": "line", "text": line.rstrip()[:400]}
        code = proc.wait()
        yield {"type": "done", "code": code}
    finally:
        if proc.poll() is None:
            proc.terminate()


ROUTES = {
    "GET /api/evals/runs": api_runs,
    "GET /api/evals/run": api_run,
    "GET /api/evals/status": api_status,
    "GET /api/evals/estimate": api_estimate,
    "POST /api/evals/start": api_start,
}
