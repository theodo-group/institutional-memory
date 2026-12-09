"""
Session 2 — After memory + new context.

Same agent, same memory stores, fresh session. Round2 docs (mounted via the
Files API) contradict round1. The agent should:
- Read memory first (INDEX.md in each /mnt/memory/<store>/)
- Notice the contradictions in the new docs
- UPDATE memory rather than appending
- Lead its answer with what changed and why

Usage:
    python run_session_2.py [--tenant acme] [--user alice] [--today 2026-12-09]
"""

from pathlib import Path

from session_runner import run_cli


# Match session 1
TEST_QUESTION = (
    "I just joined the company and I need read-only prod access to debug an "
    "issue tomorrow. What do I do? Be specific about the steps and the people "
    "I need to talk to."
)

DOCS_DIR = Path("synthetic-data/round2")
OUTPUT_DIR = Path("outputs")


def main() -> None:
    run_cli(
        header="SESSION 2",
        title="Session 2 — after memory + new context",
        docs_dir=DOCS_DIR,
        output=OUTPUT_DIR / "session2.txt",
        question=TEST_QUESTION,
        extra_instructions=(
            "These are updated and new documents. Some of them contradict things "
            "you learned in our previous session. Reconcile conflicts and note dates. "
            "If your answer differs from your previous answer, lead with what changed and why."
        ),
        description=__doc__,
    )
    print(f"\nDiff outputs/session1.txt and outputs/session2.txt — the demo lives there.")
    print(f"Inspect updated memory:  python inspect_memory.py")


if __name__ == "__main__":
    main()
