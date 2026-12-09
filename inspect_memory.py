"""
List every memory in the agent's scoped memory stores, with content previews.

Reads .stores.json (org, tenants, users); falls back to .memory_store_id.

This is your demo helper — run it between sessions to see what the agent has
chosen to remember. Great for the live demo (three terminals: session 1
output, session 2 output, this).

Usage:
    python inspect_memory.py              # list with previews
    python inspect_memory.py --full       # full content of every memory
    python inspect_memory.py --tenant acme --user alice   # only these scopes (+ org)
"""

import argparse
import os

from anthropic import Anthropic

from session_runner import fetch_store, load_stores, print_store_report, store_stats


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--full", action="store_true", help="print full content of every memory")
    parser.add_argument("--tenant", action="append", help="only show these tenants (repeatable)")
    parser.add_argument("--user", action="append", help="only show these users (repeatable)")
    args = parser.parse_args()

    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise SystemExit("Set ANTHROPIC_API_KEY before running.")

    stores = load_stores()
    targets = [("org", "org", stores["org"])]
    targets += [("tenant", f"tenant:{tid}", sid) for tid, sid in stores["tenants"].items()
                if not args.tenant or tid in args.tenant]
    targets += [("user", f"user:{uid}", sid) for uid, sid in stores["users"].items()
                if not args.user or uid in args.user]

    client = Anthropic()
    report = {}

    for scope, label, store_id in targets:
        print(f"\n{'=' * 60}\n{label}  ({store_id})\n{'=' * 60}")
        # `order_by` is no longer honored by the memory-stores list endpoint
        # (server returns a deterministic but unspecified order as of the
        # agent-memory-2026-07-22 behavior). fetch_store sorts client-side so
        # the demo output stays stable and readable.
        files = fetch_store(client, store_id)
        report[label] = store_stats(files, scope)
        if not files:
            print("(memory store is empty — has run_session_1.py been run?)")
            continue
        for path, content in files.items():
            print(f"\n--- {path}  ({len(content)} chars) ---")
            if args.full:
                print(content)
            else:
                preview = content[:400]
                print(preview + ("..." if len(content) > 400 else ""))

    print_store_report(report)


if __name__ == "__main__":
    main()
