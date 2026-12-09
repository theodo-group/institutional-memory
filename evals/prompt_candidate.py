"""
Candidate system prompt for eval-gated prompt changes: prompts.SYSTEM_PROMPT plus targeted rules.

    .venv/bin/python -m evals.run --scenario baseline --prompt evals.prompt_candidate:SYSTEM_PROMPT

When a candidate wins, fold ADDITIONS into prompts.py and reset this module to the empty diff.
"""

import prompts

PROTOCOL_ADDITIONS = ""

ANSWER_ADDITIONS = ""


def build() -> str:
    protocol = prompts.MEMORY_PROTOCOL.rstrip("\n") + "\n" + PROTOCOL_ADDITIONS if PROTOCOL_ADDITIONS else prompts.MEMORY_PROTOCOL
    answering = prompts.ANSWERING.replace("- Be concise.\n", ANSWER_ADDITIONS + "- Be concise.\n")
    parts = [prompts.ROLE, prompts.MEMORY_SCHEMA, protocol, prompts.DEFERRED, prompts.MEMORY_QUERY, answering]
    return "\n".join(p for p in parts if p)


SYSTEM_PROMPT = build()
