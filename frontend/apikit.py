"""Shared helpers for frontend/api/* modules: errors, the SDK client, stores."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent

ID_FILES = {
    "agent_id": ".agent_id",
    "environment_id": ".environment_id",
    "memory_store_id": ".memory_store_id",
}

_client = None
_client_lock = threading.Lock()


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def client():
    global _client
    with _client_lock:
        if _client is None:
            if not os.environ.get("ANTHROPIC_API_KEY"):
                raise ApiError("ANTHROPIC_API_KEY is not set (environment or .env).", 503)
            from anthropic import Anthropic

            _client = Anthropic()
        return _client


def read_ids() -> dict[str, str | None]:
    ids = {}
    for key, filename in ID_FILES.items():
        path = REPO_ROOT / filename
        ids[key] = path.read_text().strip() if path.exists() else None
    return ids


def require_ids() -> dict[str, str]:
    ids = read_ids()
    missing = [ID_FILES[k] for k, v in ids.items() if not v]
    if missing:
        raise ApiError(f"Missing {', '.join(missing)}. Run setup first.", 409)
    return ids  # type: ignore[return-value]


def stores() -> dict[str, Any]:
    """`.stores.json`, falling back to `.memory_store_id` as the org store."""
    path = REPO_ROOT / ".stores.json"
    if path.exists():
        try:
            data = json.loads(path.read_text())
            data.setdefault("tenants", {})
            data.setdefault("users", {})
            return data
        except ValueError:
            pass
    org = read_ids()["memory_store_id"]
    return {"org": org, "tenants": {}, "users": {}}


def known_store_ids() -> set[str]:
    s = stores()
    return {x for x in [s.get("org"), *s["tenants"].values(), *s["users"].values()] if x}


def resolve_store(store_id: str | None = None) -> str:
    """Return a store id the UI may touch: the org store by default, else one listed in .stores.json."""
    if not store_id:
        org = stores().get("org")
        if not org:
            raise ApiError("No memory store. Run setup first.", 409)
        return org
    if store_id not in known_store_ids():
        raise ApiError(f"Unknown memory store {store_id}.", 404)
    return store_id
