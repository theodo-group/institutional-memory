"""
Provision the three things this track needs:
  1. A Managed Agent with the full agent toolset
  2. A cloud Environment (the container the agent runs in)
  3. Scoped Memory Stores that survive across sessions:
       - org     company policies and people (shared)
       - tenant  one store per --tenant id (customer-specific facts)
       - user    one store per --user id (what this user was told, preferences)

Each store mounts at /mnt/memory/<store-name>/ inside the session container.
The agent reads and writes it with normal file tools. It persists across
sessions — that's the whole point of this track.

IDs are saved to .agent_id, .environment_id and .stores.json
({"org": id, "tenants": {tid: id}, "users": {uid: id}}). .memory_store_id
still holds the org store for backward compatibility.

Usage:
    export ANTHROPIC_API_KEY="sk-ant-..."
    python create_agent.py
    python create_agent.py --tenant acme --tenant globex --user alice --prefix im
    python create_agent.py --stores-only --tenant acme   # add stores, keep agent + env
"""

import argparse
import json
import os
from pathlib import Path

from anthropic import Anthropic

from session_runner import MODEL, STORES_FILE, create_store, load_stores, provision, resolve_system_prompt

SYSTEM_PROMPT = resolve_system_prompt()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tenant", action="append", default=[], help="tenant id (repeatable)")
    parser.add_argument("--user", action="append", default=[], help="user id (repeatable)")
    parser.add_argument("--prefix", default="im", help="name prefix for agent, environment and stores")
    parser.add_argument("--model", default=MODEL, help=f"agent model (default {MODEL})")
    parser.add_argument("--stores-only", action="store_true",
                        help="only create missing tenant/user stores and merge them into .stores.json")
    args = parser.parse_args()

    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise SystemExit("Set ANTHROPIC_API_KEY before running.")

    client = Anthropic()
    if args.stores_only:
        add_stores(client, args)
        return
    result = provision(
        client, prefix=args.prefix, tenant_ids=args.tenant, user_ids=args.user,
        system_prompt=SYSTEM_PROMPT, model=args.model,
    )
    stores = result["stores"]

    Path(".agent_id").write_text(result["agent_id"])
    Path(".environment_id").write_text(result["environment_id"])
    STORES_FILE.write_text(json.dumps(stores, indent=2) + "\n")
    Path(".memory_store_id").write_text(stores["org"])

    print(f"Agent created:        {result['agent_id']}")
    print(f"Environment created:  {result['environment_id']}")
    print(f"Org store:            {stores['org']}")
    for tid, sid in stores["tenants"].items():
        print(f"Tenant store {tid:9} {sid}")
    for uid, sid in stores["users"].items():
        print(f"User store {uid:11} {sid}")

    print("\nSetup complete.")
    print(f"  Inspect the org store in the Console at:")
    print(f"    https://platform.claude.com/memory-stores/{stores['org']}")
    print(f"  Or programmatically with:  python inspect_memory.py")
    print(f"\nNext:  python run_session_1.py"
          + (f" --tenant {args.tenant[0]}" if args.tenant else "")
          + (f" --user {args.user[0]}" if args.user else ""))


def add_stores(client: Anthropic, args: argparse.Namespace) -> None:
    stores = load_stores()
    for tid in args.tenant:
        if tid not in stores["tenants"]:
            stores["tenants"][tid] = create_store(client, args.prefix, "tenant", tid)
            print(f"Tenant store {tid:9} {stores['tenants'][tid]}")
    for uid in args.user:
        if uid not in stores["users"]:
            stores["users"][uid] = create_store(client, args.prefix, "user", uid)
            print(f"User store {uid:11} {stores['users'][uid]}")
    STORES_FILE.write_text(json.dumps(stores, indent=2) + "\n")
    print(f"Updated {STORES_FILE}")


if __name__ == "__main__":
    main()
