# Option 2 — Institutional Memory Agent

**Concept landed:** Memory & context engineering
**Tech:** [Claude Managed Agents](https://platform.claude.com/docs/en/managed-agents/overview) + the [Memory tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool)
**Time:** 60 minutes
**Output:** An agent that visibly gets sharper across multiple sessions on the same domain.

## The pitch

Memory is the concept enterprise clients ask about most and understand least. Most people think it means "a vector database for documents." It doesn't — it means **the agent decides what to remember, what to forget, and what to update when it learns something new.**

You'll build an agent that runs two sessions on the same domain. Between the two sessions, the agent's memory persists. New information in session 2 contradicts session 1. The agent should reconcile, update, and answer better than it did the first time.

That's the demo: same question, two sessions, visibly sharper answer.

## Setup (5 min)

You need a workspace API key on the Console (your hackathon team workspace).

```bash
cd 02-institutional-memory-agent
pip install -r requirements.txt
export ANTHROPIC_API_KEY="sk-ant-..."
```

That's it. No infrastructure to spin up. Managed Agents handles the runtime.

### Local test UI

A browser UI for chatting with the agent while you watch its memory store change live:

```bash
.venv/bin/python frontend/server.py     # then open http://127.0.0.1:8765
```

It reads `ANTHROPIC_API_KEY` from the environment or from `.env` at the repo root, and can run the
`create_agent.py` setup for you if the ID files are missing. The three demo steps replay session 1
(round1 docs), session 2 (round2 docs) and then a docs-free session that answers from memory alone.
Notes light up while the agent reads or writes them, and an updated note opens on what changed.

## Pick a scenario card

Four cards in [`scenario-cards.md`](./scenario-cards.md). Each is a persona that benefits from memory across sessions. Pick one.

## Core build (25 min)

1. **Create the agent.** Run `python create_agent.py`. This creates a Managed Agent with the Memory tool enabled, a system prompt tuned to your scenario, and saves the agent ID to `.agent_id`.

2. **Run session 1.** Run `python run_session_1.py`. This:
   - Uploads the docs from `synthetic-data/round1/` via the Files API
   - Starts a session that asks the agent to read them and answer a baseline question
   - Captures the answer in `outputs/session1.txt`

3. **Run session 2.** Run `python run_session_2.py`. This:
   - Uploads `synthetic-data/round2/` (which contradicts or updates round 1)
   - Starts a *new* session against the *same* agent
   - Asks the same question
   - Captures the answer in `outputs/session2.txt`

4. **Compare.** Open both outputs. The session 2 answer should:
   - Acknowledge the conflict
   - Reflect the newer information
   - Reference what it learned in session 1 via its memory store

By minute 30 you have two sessions to compare and a clear "the agent learned something" moment.

## Stretch goals (20 min — pick at least one)

See [`stretch-goals.md`](./stretch-goals.md).

**Tier 1 — Make memory deliberate:**
- Add explicit memory instructions to the system prompt. Tell the agent what kinds of things to remember and what to ignore.
- Add a sub-agent that curates the memory store (the "memory curator" pattern).

**Tier 2 — Make memory resilient:**
- Adversarial test: feed it deliberately wrong information in session 2 and see if it spots the contradiction.
- Add a third session where you ask: "What have you learned?" and see what the agent says.

**Tier 3 — Make memory production-shaped:**
- Tie memory to a customer ID via metadata so the agent has per-tenant memory.
- Use Files API to attach growing document sets across multiple sessions and watch context grow.

## Two-minute demo

Side-by-side terminal windows:
- Left: session 1 answer
- Right: session 2 answer (same question, after memory + new context)

Read both out loud. Let the room see the agent's answer sharpen. Then open the memory store on the third terminal — show what the agent chose to remember.

## What's in this folder

```
02-institutional-memory-agent/
├── README.md                      (you are here)
├── scenario-cards.md
├── stretch-goals.md
├── requirements.txt
├── create_agent.py                (creates the Managed Agent with Memory tool)
├── run_session_1.py               (session 1 — uses round1 docs)
├── run_session_2.py               (session 2 — adds round2 docs, asks same question)
├── stretch_memory_curator.py      (stretch: curator sub-agent)
└── synthetic-data/
    ├── round1/                    (initial context — onboarding handbook, policies, customer cases)
    └── round2/                    (updates and contradictions)
```

## Production upgrades

### Scoped memory stores

Memory is split into three stores, created by `create_agent.py` and recorded in `.stores.json` (`{"org": id, "tenants": {tid: id}, "users": {uid: id}}`). `.memory_store_id` still holds the org store.

| Scope | Store name | Mount | Access | What belongs there |
| --- | --- | --- | --- | --- |
| org | `<prefix>-org` | `/mnt/memory/<prefix>-org/` | read_write when the session brings docs, else read_only | Company policies, processes, people, services |
| tenant | `<prefix>-tenant-<tid>` | `/mnt/memory/<prefix>-tenant-<tid>/` | read_write | Facts about that customer only |
| user | `<prefix>-user-<uid>` | `/mnt/memory/<prefix>-user-<uid>/` | read_write | What the user was told, their preferences, `session-log.md` |

The mount directory is the store name. The API reports it in `session.resources[].mount_path`. Each mount gets its own `instructions` (under 4096 chars) covering its purpose, the INDEX-first retrieval rule and its budget. A session mounts the org store plus the stores for **its** `--tenant` and `--user` only. `session_runner.build_resources` raises an error if the tenant or user has no store, so another tenant's store is never mounted. The tenant and user ids are also stored in the session `metadata`.

```bash
python create_agent.py --tenant acme --tenant globex --user alice   # fresh agent + env + stores
python create_agent.py --stores-only --tenant initech               # add stores, keep agent + env
python run_session_1.py --tenant acme --user alice --today 2026-01-20
python run_session_2.py --tenant acme --user alice                  # --today defaults to date.today()
python inspect_memory.py [--full] [--tenant acme] [--user alice]
```

### Retrieval and context budget

- Docs are no longer pasted into the prompt. They are uploaded with the Files API and mounted as `file` resources at `/mnt/session/uploads/docs/<name>`. The API moves any mount path outside `/mnt/session/uploads/` under it. Uploads are cached by sha256 in `.file_cache.json` (gitignored), so unchanged docs are not uploaded again. A cached id that no longer exists is uploaded again.
- Each store keeps an `INDEX.md` (format in `prompts.py`). The agent reads the index first, then opens only the relevant files.
- If `tools/memq.py` exists, it is mounted at `/mnt/session/uploads/tools/memq.py` through the same file cache. It gives read-only SQL over the fact blocks, and `--check` validates them. Pass `mount_memq=False` to `run_session` to skip it.
- Memory budget, set in the mount instructions and checked by `store_stats`: org has 20 files and 40k chars, tenant 10 files and 20k chars, user 5 files and 8k chars, with at most 8k chars per file (4k for user). Every session ends with a store size report. `inspect_memory.py` shows the same report for all stores.
- The first user message starts with `Today's date: YYYY-MM-DD`. The date defaults to `date.today()` and can be overridden with `--today`.
- Spend cap: every session is created with `budget={"type": "limit", "max_list_cost": {"amount": "200", "currency": "USD"}}`, a $2.00 list-cost ceiling. Change it with `--max-cost-cents`, or pass `0` for no cap. If the cap is hit, the session goes idle with `stop_reason=budget_reached` and the script prints a warning. The cumulative `usage` (tokens, `list_cost`) is printed after each session.

For evals, `session_runner.provision(client, prefix=..., tenant_ids=..., user_ids=...)` creates isolated throwaway resources without writing any dot-files. `run_session(...)` returns a `SessionResult` with `session_id`, `answer`, `tool_events`, `memory_writes`, `usage`, `mounts`, `stop_reason` and `store_stats`.
