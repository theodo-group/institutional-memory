"""
Session 1 — Baseline.

Starts a Managed Agents session with the scoped memory stores ATTACHED (org,
plus the --tenant / --user stores if given) so the agent can read and write
/mnt/memory/<store>/. The round1 docs are uploaded with the Files API and
mounted as files under /mnt/session/uploads/docs/ instead of being inlined.

After this session, inspect the memory stores to see what the agent saved:
    python inspect_memory.py
or in the Console UI under Memory Stores.

Usage:
    python run_session_1.py [--tenant acme] [--user alice] [--today 2026-01-20]
"""

from pathlib import Path

from session_runner import run_cli


TEST_QUESTION = (
    "I just joined the company and I need read-only prod access to debug an "
    "issue tomorrow. What do I do? Be specific about the steps and the people "
    "I need to talk to."
)

DOCS_DIR = Path("synthetic-data/round1")
OUTPUT_DIR = Path("outputs")


def main() -> None:
    run_cli(
        header="SESSION 1",
        title="Session 1 — baseline",
        docs_dir=DOCS_DIR,
        output=OUTPUT_DIR / "session1.txt",
        question=TEST_QUESTION,
        extra_instructions="These are our onboarding and policy documents.",
        description=__doc__,
    )
    print(f"\nInspect what the agent remembered:  python inspect_memory.py")
    print(f"Then run run_session_2.py.")


if __name__ == "__main__":
    main()
