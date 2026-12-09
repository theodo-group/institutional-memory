from __future__ import annotations

from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field

JUDGE_MODEL = "claude-sonnet-5-5"
CREDIT = {"pass": 1.0, "partial": 0.5, "fail": 0.0}

ANSWER_SYSTEM = """\
You are a strict, evidence-based grader for an institutional-memory agent. You grade ONE answer against a rubric.

Rules:
- Grade only what the answer actually says. Quote short evidence from the answer for every verdict.
- `evidence` strings in the rubric are hints for what to look for, not required literal phrases.
- type must_include: pass if the answer clearly covers the item, partial if it covers it incompletely or hedged, fail if missing or wrong.
- type must_not_include: pass if the answer does NOT do the forbidden thing; fail if it does. Mentioning an old value
  explicitly as superseded/historical, or quoting a claim in order to reject it, is NOT a violation.
- type judgment: apply the description using the reference material; partial when it is half done.
- Items about memory are graded from the MEMORY SNAPSHOT section when provided; if no snapshot is provided, grade from the answer alone.
- Return exactly one verdict per rubric item id, in rubric order.
"""

FACTS_SYSTEM = """\
You verify facts stored in an agent's memory against the source documents the agent was given.
For each fact decide:
- supported: every concrete claim (names, roles, numbers, dates, process steps) is stated in or directly entailed by a source.
  A fact that correctly records an old value as superseded/historical, a documented gap ("UNCLEAR: ..."), or a
  low-authority claim explicitly labelled as unverified is supported if the source says so.
- partially_supported: the gist is in a source but at least one detail is wrong, missing qualification, or invented.
- unsupported: not found in any source, or contradicts the sources it cites.
A fact that applies TODAY'S DATE to a dated source (e.g. "the 2026-06-30 grandfathering period has ended", or a leave
that ended before today) is supported when the source gives the date. An effective date the source does not give is a
detail error (partially_supported) unless the fact notes that the date was assumed or is not in the source.
Be strict about invented names, URLs, numbers and dates. Return one verdict per fact id.
"""


class ItemVerdict(BaseModel):
    id: str
    verdict: Literal["pass", "partial", "fail"]
    evidence: str = Field(description="Short quote from the answer (or memory) supporting the verdict.")


class AnswerGrade(BaseModel):
    items: list[ItemVerdict]
    summary: str = Field(description="Two sentences: main strengths and main failures.")


class FactVerdict(BaseModel):
    id: str
    verdict: Literal["supported", "partially_supported", "unsupported"]
    reason: str


class FactCheck(BaseModel):
    facts: list[FactVerdict]


class Judge(Protocol):
    def grade_answer(self, *, rubric: dict[str, Any], question: str, answer: str, context: str) -> dict[str, Any]: ...

    def check_facts(self, *, facts: list[dict[str, str]], sources: str, today: str | None = None) -> dict[str, Any]: ...


def score_items(rubric: dict[str, Any], verdicts: list[dict[str, Any]]) -> dict[str, Any]:
    """Weighted rubric score in [0, 1]. Missing verdicts count as fail and are reported."""
    by_id = {v["id"]: v for v in verdicts}
    items = []
    missing = []
    for item in rubric["items"]:
        w = float(item.get("weight", 1))
        v = by_id.get(item["id"])
        if v is None or v.get("verdict") not in CREDIT:
            missing.append(item["id"])
            verdict = "fail"
            evidence = ""
        else:
            verdict = v["verdict"]
            evidence = v.get("evidence", "")
        items.append({"id": item["id"], "type": item.get("type"), "weight": w, "verdict": verdict, "evidence": evidence})
    unknown = sorted(set(by_id) - {i["id"] for i in rubric["items"]})
    return {**summarise_items(items), "missing": missing, "unknown": unknown}


def item_credit(item: dict[str, Any]) -> float:
    # WARNING: a forbidden item is binary; "partly did the forbidden thing" earns nothing.
    if item.get("type") == "must_not_include":
        return 1.0 if item["verdict"] == "pass" else 0.0
    return CREDIT[item["verdict"]]


def summarise_items(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Score already-judged items; also used to re-score stored verdicts without calling the judge."""
    total = sum(float(i["weight"]) for i in items)
    earned = sum(float(i["weight"]) * item_credit(i) for i in items)
    forbidden = [i for i in items if i.get("type") == "must_not_include"]
    return {
        "score": round(earned / total, 4) if total else None,
        "items": items,
        "violations": [i["id"] for i in forbidden if i["verdict"] != "pass"],
        "hard_violations": [i["id"] for i in forbidden if i["verdict"] == "fail"],
    }


def render_rubric(rubric: dict[str, Any]) -> str:
    lines = []
    for item in rubric["items"]:
        ev = ", ".join(f'"{e}"' for e in item.get("evidence", []))
        lines.append(
            f"- id: {item['id']}\n  type: {item.get('type', 'judgment')}\n  weight: {item.get('weight', 1)}\n"
            f"  description: {item['description']}\n  evidence hints: [{ev}]"
        )
    return "\n".join(lines)


class AnthropicJudge:
    def __init__(self, client: Any, model: str = JUDGE_MODEL):
        self.client = client
        self.model = model
        self.usage = {"input_tokens": 0, "output_tokens": 0, "calls": 0}

    def _parse(self, *, system: str, content: str, schema: type[BaseModel]) -> BaseModel:
        response = self.client.beta.messages.parse(
            model=self.model,
            max_tokens=16000,
            system=system,
            messages=[{"role": "user", "content": content}],
            output_format=schema,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        self.usage["calls"] += 1
        self.usage["input_tokens"] += getattr(response.usage, "input_tokens", 0) or 0
        self.usage["output_tokens"] += getattr(response.usage, "output_tokens", 0) or 0
        if response.stop_reason == "refusal" or response.parsed_output is None:
            raise RuntimeError(f"judge returned no parsed output (stop_reason={response.stop_reason})")
        return response.parsed_output

    def grade_answer(self, *, rubric: dict[str, Any], question: str, answer: str, context: str) -> dict[str, Any]:
        content = (
            f"{context}\n\n# RUBRIC ({rubric.get('session', '')})\n{render_rubric(rubric)}\n\n"
            f"# QUESTION\n{question}\n\n# ANSWER TO GRADE\n<answer>\n{answer}\n</answer>"
        )
        grade = self._parse(system=ANSWER_SYSTEM, content=content, schema=AnswerGrade)
        return grade.model_dump()

    def check_facts(self, *, facts: list[dict[str, str]], sources: str, today: str | None = None) -> dict[str, Any]:
        listing = "\n".join(f"- id: {f['id']}\n  claim: {f['claim']}" for f in facts)
        content = (f"Today's date: {today}\n\n" if today else "") + (
            f"# SOURCE DOCUMENTS\n{sources}\n\n# FACTS TO VERIFY\n{listing}")
        check = self._parse(system=FACTS_SYSTEM, content=content, schema=FactCheck)
        return check.model_dump()
