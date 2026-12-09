import importlib
import os
import sys
from datetime import date
from pathlib import Path

import dotenv
import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def server(monkeypatch):
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **k: False)
    cwd = os.getcwd()
    sys.path.insert(0, str(ROOT / "frontend"))
    try:
        sys.modules.pop("server", None)
        yield importlib.import_module("server")
    finally:
        sys.modules.pop("server", None)
        sys.path.remove(str(ROOT / "frontend"))
        os.chdir(cwd)


@pytest.mark.parametrize("doc_set", ["none", "round1", "round2"])
def test_every_ui_message_carries_todays_date(server, doc_set):
    if not hasattr(server, "build_user_message"):
        pytest.skip("chat goes through session_runner.run_session, which injects the date itself")
    message = server.build_user_message("Who owns payment-service?", doc_set, today=date(2026, 12, 9))
    assert "Today's date: 2026-12-09" in message
    assert message.rstrip().endswith("Who owns payment-service?")
