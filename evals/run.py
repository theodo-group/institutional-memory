"""
Multi-session memory eval suite.

    .venv/bin/python -m evals.run --scenario baseline [--today 2026-12-09]
    .venv/bin/python -m evals.run --all
    .venv/bin/python -m evals.run --validate               # offline: load every scenario/rubric/ledger
    .venv/bin/python -m evals.run --rescore evals/results/<ts>   # re-judge saved answers + stores
    .venv/bin/python -m evals.run --rescore evals/results/<ts> --no-judge   # recompute memory metrics, keep judgments

Each scenario provisions its OWN prefixed agent, environment and memory stores via session_runner.provision()
and tears them down afterwards (--keep-resources to keep them). Exit code 1 if any threshold in
evals/thresholds.json fails, 2 on usage errors.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from evals import report
from evals import spec as sp
from evals.harness import ReplayBackend, RunOutcome, carry_judgments, run_scenario
from evals.judge import JUDGE_MODEL, AnthropicJudge

RESULTS_DIR = sp.EVALS_DIR / "results"


class LiveBackend:
    def __init__(self, client: Any, *, budget_cents: int | None, verbose: bool, system_prompt: str | None,
                 model: str | None, memory_mode: str = "inline", prefetch: bool = False):
        import session_runner as sr

        self.sr = sr
        self.client = client
        self.budget = sr.budget_param(budget_cents)
        self.verbose = verbose
        self.system_prompt = system_prompt
        self.model = model
        self.memory_mode = memory_mode
        self.prefetch = prefetch
        self.provisioned: list[dict[str, Any]] = []

    def provision(self, scenario: sp.Scenario, prefix: str) -> dict[str, Any]:
        kwargs: dict[str, Any] = dict(prefix=prefix, tenant_ids=scenario.tenants, user_ids=scenario.users,
                                      system_prompt=self.system_prompt)
        if self.model:
            kwargs["model"] = self.model
        prov = self.sr.provision(self.client, **kwargs)
        self.provisioned.append(prov)
        return prov

    def run_session(self, prov: dict[str, Any], session: sp.SessionSpec, today: date) -> RunOutcome:
        res = self.sr.run_session(
            self.client, agent_id=prov["agent_id"], environment_id=prov["environment_id"], stores=prov["stores"],
            question=session.question, title=session.title or session.id, doc_paths=session.doc_paths(),
            today=today, tenant_id=session.tenant, user_id=session.user,
            extra_instructions=session.extra_instructions, verbose=self.verbose, budget=self.budget,
            report_stores=False, memory_mode=self.memory_mode, prefetch_memory=self.prefetch,
        )
        return RunOutcome(
            session_id=res.session_id, answer=res.answer, usage=res.usage, memory_writes=res.memory_writes,
            tool_events=res.tool_events,
            stop_reason=res.stop_reason, tool_calls=len(res.tool_events),
            errors=list(getattr(res, "errors", [])) + ([f"memory phase: {res.memory_error or res.memory_stop_reason}"]
                                                       if res.memory_status == "error" else []),
            timings=dict(res.timings), memory_mode=res.memory_mode, memory_summary=res.memory_summary,
        )

    def fetch_stores(self, prov: dict[str, Any]) -> dict[str, dict[str, str]]:
        stores = prov["stores"]
        out = {"org": self.sr.fetch_store(self.client, stores["org"])}
        for tid, sid in stores.get("tenants", {}).items():
            out[f"tenant:{tid}"] = self.sr.fetch_store(self.client, sid)
        for uid, sid in stores.get("users", {}).items():
            out[f"user:{uid}"] = self.sr.fetch_store(self.client, sid)
        return out

    def teardown(self) -> None:
        for prov in self.provisioned:
            self.sr.teardown(self.client, prov, verbose=self.verbose)


def git_rev() -> str:
    try:
        rev = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                             cwd=sp.REPO_ROOT, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "prompts.py", "session_runner.py",
                                "memory_facts.py", "evals"], capture_output=True, text=True, cwd=sp.REPO_ROOT).stdout
        return rev + ("+dirty" if dirty.strip() else "")
    except Exception:
        return "?"


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="python -m evals.run", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--scenario", action="append", default=[], help="scenario name (repeatable)")
    p.add_argument("--all", action="store_true", help="run every scenario in evals/scenarios/")
    p.add_argument("--today", default=None,
                   help="date given to the agent (YYYY-MM-DD); default: today, or the original run's date with --rescore")
    p.add_argument("--judge-model", default=JUDGE_MODEL)
    p.add_argument("--no-judge", action="store_true", help="skip LLM judging (memory metrics only)")
    p.add_argument("--precision-sample", type=int, default=8, help="facts sampled per precision check")
    p.add_argument("--budget-cents", type=int, default=200, help="per-session spend cap (0 = none)")
    p.add_argument("--agent-model", default=None, help="override the agent model passed to provision()")
    p.add_argument("--prompt", default=None, help="python path MODULE:ATTR of an alternative system prompt")
    p.add_argument("--prefix", default="eval", help="name prefix of the throwaway resources provisioned per scenario")
    p.add_argument("--prefetch", action="store_true",
                   help="inject the server-side relevant-fact table into turn 1 (run_session prefetch_memory)")
    p.add_argument("--memory-mode", choices=["inline", "deferred"], default="inline",
                   help="inline: memory written before the answer; deferred: answer turn, then a memory turn")
    p.add_argument("--keep-resources", action="store_true", help="do not tear down provisioned resources")
    p.add_argument("--rescore", type=Path, default=None, help="results dir of a previous run to re-judge")
    p.add_argument("--validate", action="store_true", help="validate scenario specs and exit (offline)")
    p.add_argument("--out", type=Path, default=RESULTS_DIR)
    p.add_argument("--quiet", action="store_true")
    return p.parse_args(argv)


def load_prompt(ref: str | None) -> str | None:
    if not ref:
        return None
    module, _, attr = ref.partition(":")
    import importlib

    return getattr(importlib.import_module(module), attr or "SYSTEM_PROMPT")


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    names = sp.list_scenarios() if args.all else args.scenario
    if args.rescore and not names:
        prev = json.loads((args.rescore / "results.json").read_text())
        names = [s["scenario"] for s in prev["scenarios"]]
    if not names:
        print("Pass --scenario NAME (repeatable) or --all. Available: " + ", ".join(sp.list_scenarios()))
        return 2
    try:
        scenarios = [sp.load_scenario(n) for n in names]
    except (FileNotFoundError, ValueError) as exc:
        print(f"invalid scenario spec: {exc}")
        return 2
    if args.validate:
        for s in scenarios:
            print(f"ok  {s.name}: {len(s.sessions)} sessions, rubrics {[x.rubric for x in s.sessions]}")
        return 0

    if args.today:
        today = date.fromisoformat(args.today)
    elif args.rescore:
        prev_run = json.loads((args.rescore / "results.json").read_text())
        prev_today = prev_run.get("today") or next((s.get("today") for s in prev_run.get("scenarios", []) if s.get("today")), None)
        today = date.fromisoformat(prev_today) if prev_today else date.today()
    else:
        today = date.today()
    needs_api = not args.no_judge or not args.rescore
    if needs_api and not os.environ.get("ANTHROPIC_API_KEY"):
        print("Set ANTHROPIC_API_KEY (or use --rescore with --no-judge).")
        return 2
    from anthropic import Anthropic

    client = Anthropic() if needs_api else None
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = args.out / run_id
    raw_dir = out_dir / "raw"
    log = (lambda _m: None) if args.quiet else (lambda m: print(m, flush=True))
    thresholds = sp.load_thresholds()

    previous = json.loads((args.rescore / "results.json").read_text()) if args.rescore else None
    live = None
    if not args.rescore:
        live = LiveBackend(client, budget_cents=args.budget_cents or None, verbose=not args.quiet,
                           system_prompt=load_prompt(args.prompt), model=args.agent_model,
                           memory_mode=args.memory_mode, prefetch=args.prefetch)

    results = []
    try:
        for scenario in scenarios:
            judge = None if args.no_judge else AnthropicJudge(client, model=args.judge_model)
            if previous is not None:
                prev = next((r for r in previous["scenarios"] if r["scenario"] == scenario.name), None)
                if prev is None:
                    print(f"{scenario.name}: not in {args.rescore}, skipped")
                    continue
                backend: Any = ReplayBackend(prev, args.rescore / "raw")
                if not args.rescore.resolve() == out_dir.resolve():
                    _copy_raw(args.rescore / "raw" / scenario.name, raw_dir / scenario.name)
                rec_raw = None
            else:
                backend = live
                rec_raw = raw_dir
            prefix = f"{args.prefix}-{scenario.name}-{run_id}"
            r = run_scenario(scenario, backend=backend, judge=judge, today=today, prefix=prefix,
                             precision_k=args.precision_sample, raw_dir=rec_raw, log=log)
            if previous is not None and judge is None:
                carry_judgments(r, prev)
            r["checks"] = report.check_thresholds(r, sp.thresholds_for(thresholds, scenario.name),
                                                  len(scenario.sessions))
            r["passed"] = report.passed(r["checks"])
            results.append(r)
            log(f"[{scenario.name}] {'PASS' if r['passed'] else 'FAIL'}")
    finally:
        if live is not None and not args.keep_resources:
            live.teardown()

    run = {
        "run_id": run_id,
        "today": today.isoformat(),
        "git": git_rev(),
        "judge_model": None if args.no_judge else args.judge_model,
        "prompt": args.prompt or "prompts.SYSTEM_PROMPT",
        "memory_mode": args.memory_mode,
        "prefetch": args.prefetch,
        "rescored_from": str(args.rescore) if args.rescore else None,
        "thresholds": thresholds,
        "passed": bool(results) and all(r["passed"] for r in results),
        "scenarios": results,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.json").write_text(json.dumps(run, indent=2, default=str))
    summary = report.render_summary(run)
    (out_dir / "summary.md").write_text(summary)
    print(summary)
    print(f"Results: {out_dir}")
    return 0 if run["passed"] else 1


def _copy_raw(src: Path, dst: Path) -> None:
    import shutil

    if src.exists():
        shutil.copytree(src, dst, dirs_exist_ok=True)


if __name__ == "__main__":
    sys.exit(main())
