"""
Stretch goal: the Memory Curator sub-agent.

After multiple sessions, the main agent's memory store can become messy —
duplicates, stale facts, contradictions that were never resolved.

This script creates a SECOND agent whose only job is to curate memory:
- Read the main agent's memory store
- Merge duplicates
- Flag unresolved contradictions
- Prune anything that's no longer load-bearing

In a real system, you'd run this on a schedule (a Routine!).

It is now a thin wrapper over the phased curator (`python -m curator.run`, see
docs/curator.md): LLM passes only stage proposals, and the deep pass (Python)
is the only writer, behind curator.safety.guard.

Usage:
    python stretch_memory_curator.py [--scope org|tenant:<id>|user:<id>] [--sessions <ids>] [--dry-run]
"""

import argparse
import os
import sys
from datetime import date

from anthropic import Anthropic

from curator.run import (
    LIGHT_MODEL,
    REM_MODEL,
    CuratorConfig,
    ensure_staging_store,
    parse_scope,
    run_curator,
)
from curator.staging import new_run_id
from session_runner import load_stores


def main() -> None:
    parser = argparse.ArgumentParser(description="Phased memory curator over the local .stores.json stores")
    parser.add_argument("--prefix", default="im")
    parser.add_argument("--scope", default="org")
    parser.add_argument("--sessions", nargs="*", default=[])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--approve", choices=("auto", "manual"), default="auto")
    parser.add_argument("--today", type=date.fromisoformat, default=None)
    args = parser.parse_args()

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise SystemExit("Set ANTHROPIC_API_KEY before running.")

    stores = load_stores()
    kind, ident = parse_scope(args.scope)
    target = stores["org"] if kind == "org" else stores[f"{kind}s"].get(ident)
    if not target:
        raise SystemExit(f"No store for scope {args.scope} in .stores.json")

    client = Anthropic(api_key=api_key)

    # Run a curation session. In production this would be a scheduled Routine.
    cfg = CuratorConfig(
        prefix=args.prefix,
        scope=args.scope,
        target_store_id=target,
        staging_store_id=ensure_staging_store(client, args.prefix, args.scope),
        run_id=new_run_id(),
        today=args.today or date.today(),
        session_ids=args.sessions,
        dry_run=args.dry_run,
        approve=args.approve,
        light_model=LIGHT_MODEL,  # Fast, cheap, sufficient for housekeeping
        rem_model=REM_MODEL,
    )
    result = run_curator(client, cfg)

    print("\n=== CURATOR REPORT ===")
    print(result.report.to_markdown())
    sys.exit(0 if not result.report.rejected.get("*") else 1)


if __name__ == "__main__":
    main()
