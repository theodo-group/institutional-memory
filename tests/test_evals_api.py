import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["EVALS_RESULTS_DIR"] = str(ROOT / "tests" / "fixtures" / "evals_xss")
sys.path.insert(0, str(ROOT))

from frontend.api import evals  # noqa: E402


def test_runs_and_run_detail_carry_untrusted_text_verbatim():
    runs = evals.api_runs()["runs"]
    assert runs[0]["scenarios"]["adversarial"]["passed"] is False
    detail = evals.api_run({"query": {"id": "20260101T000000Z"}})
    assert detail["scenarios"][0]["sessions"][0]["answer"] == "<img src=x onerror=alert(1)>"


def test_threshold_status():
    assert evals.judge_status(0.62, ">=", 0.6) == "warn"
    assert evals.judge_status(0, "<=", 0) == "ok"
    assert evals.judge_status(1, "<=", 0) == "bad"
    assert evals.judge_status(None, ">=", 1) == "none"


def test_start_requires_key_and_confirm(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert list(evals.api_start({"scenario": "baseline"}))[0]["type"] == "error"
