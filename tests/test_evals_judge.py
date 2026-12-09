import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evals import judge as jd  # noqa: E402

RUBRIC = {
    "session": "t",
    "items": [
        {"id": "a", "description": "A", "weight": 3, "type": "must_include", "evidence": ["x"]},
        {"id": "b", "description": "B", "weight": 1, "type": "judgment"},
        {"id": "c", "description": "C", "weight": 2, "type": "must_not_include", "evidence": []},
    ],
}


def test_score_items_weighted_with_partial_credit():
    s = jd.score_items(RUBRIC, [
        {"id": "a", "verdict": "pass", "evidence": "q"},
        {"id": "b", "verdict": "partial", "evidence": ""},
        {"id": "c", "verdict": "fail", "evidence": "did it"},
    ])
    assert s["score"] == round((3 + 0.5) / 6, 4)
    assert s["violations"] == ["c"]
    assert s["missing"] == [] and s["unknown"] == []


def test_missing_and_unknown_verdicts():
    s = jd.score_items(RUBRIC, [{"id": "a", "verdict": "pass"}, {"id": "zzz", "verdict": "pass"}])
    assert s["missing"] == ["b", "c"]
    assert s["unknown"] == ["zzz"]
    assert s["score"] == 0.5
    assert s["violations"] == ["c"]


def test_render_rubric_lists_every_item():
    text = jd.render_rubric(RUBRIC)
    assert text.count("- id:") == 3 and "must_not_include" in text and '"x"' in text


class FakeMessages:
    def __init__(self, parsed, stop_reason="end_turn"):
        self.parsed = parsed
        self.stop_reason = stop_reason
        self.calls = []

    def parse(self, **kw):
        self.calls.append(kw)
        return SimpleNamespace(parsed_output=self.parsed, stop_reason=self.stop_reason,
                               usage=SimpleNamespace(input_tokens=100, output_tokens=20))


def fake_client(parsed, stop_reason="end_turn"):
    msgs = FakeMessages(parsed, stop_reason)
    return SimpleNamespace(beta=SimpleNamespace(messages=msgs)), msgs


def test_anthropic_judge_uses_structured_output_and_tracks_usage():
    grade = jd.AnswerGrade(items=[jd.ItemVerdict(id="a", verdict="pass", evidence="e")], summary="s")
    client, msgs = fake_client(grade)
    j = jd.AnthropicJudge(client)
    out = j.grade_answer(rubric=RUBRIC, question="Q?", answer="ANSWER", context="CTX")
    assert out["items"][0]["verdict"] == "pass"
    call = msgs.calls[0]
    assert call["model"] == "claude-sonnet-5-5"
    assert call["output_format"] is jd.AnswerGrade
    assert "ANSWER" in call["messages"][0]["content"] and "CTX" in call["messages"][0]["content"]
    assert j.usage == {"input_tokens": 100, "output_tokens": 20, "calls": 1}


def test_fact_check_and_refusal():
    check = jd.FactCheck(facts=[jd.FactVerdict(id="f1", verdict="unsupported", reason="r")])
    client, msgs = fake_client(check)
    out = jd.AnthropicJudge(client).check_facts(facts=[{"id": "f1", "claim": "c"}], sources="SRC")
    assert out["facts"][0]["verdict"] == "unsupported"
    assert "SRC" in msgs.calls[0]["messages"][0]["content"]
    client, _ = fake_client(None, stop_reason="refusal")
    with pytest.raises(RuntimeError):
        jd.AnthropicJudge(client).check_facts(facts=[], sources="")
