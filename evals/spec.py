from __future__ import annotations

import glob
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

EVALS_DIR = Path(__file__).resolve().parent
REPO_ROOT = EVALS_DIR.parent
SCENARIOS_DIR = EVALS_DIR / "scenarios"
RUBRICS_DIR = EVALS_DIR / "rubrics"
THRESHOLDS_FILE = EVALS_DIR / "thresholds.json"
RUBRIC_TYPES = {"must_include", "must_not_include", "judgment"}


@dataclass
class SessionSpec:
    id: str
    question: str
    rubric: str
    docs: list[str] = field(default_factory=list)
    tenant: str | None = None
    user: str | None = None
    title: str | None = None
    references: list[str] = field(default_factory=list)
    extra_instructions: str | None = None

    def doc_paths(self) -> list[Path]:
        out: list[Path] = []
        for pattern in self.docs:
            matches = sorted(glob.glob(str(REPO_ROOT / pattern)))
            if not matches:
                raise FileNotFoundError(f"session {self.id}: no docs match {pattern!r}")
            out += [Path(m) for m in matches]
        return out


@dataclass
class Scenario:
    name: str
    description: str
    sessions: list[SessionSpec]
    tenants: list[str] = field(default_factory=list)
    users: list[str] = field(default_factory=list)
    ledger: str | None = None
    ledger_from: str | None = None
    canaries: str | None = None
    precision_sessions: list[str] = field(default_factory=list)
    references: list[str] = field(default_factory=list)
    adversarial: dict[str, Any] | None = None
    split: str | None = None

    def session_ids(self) -> list[str]:
        return [s.id for s in self.sessions]

    def ledger_applies(self, session_id: str) -> bool:
        if not self.ledger:
            return False
        if not self.ledger_from:
            return True
        ids = self.session_ids()
        return ids.index(session_id) >= ids.index(self.ledger_from)


def _read_yaml(path: Path) -> Any:
    with open(path) as fh:
        return yaml.safe_load(fh)


def load_scenario(name_or_path: str) -> Scenario:
    path = Path(name_or_path)
    if not path.suffix:
        path = SCENARIOS_DIR / f"{name_or_path}.yaml"
    raw = _read_yaml(path)
    sessions = [SessionSpec(**s) for s in raw.pop("sessions")]
    precision = raw.pop("precision_sessions", None)
    scenario = Scenario(sessions=sessions, **raw)
    scenario.precision_sessions = precision if precision is not None else [sessions[-1].id]
    validate_scenario(scenario)
    return scenario


def list_scenarios() -> list[str]:
    return sorted(p.stem for p in SCENARIOS_DIR.glob("*.yaml"))


def load_rubric(name: str) -> dict[str, Any]:
    rubric = _read_yaml(RUBRICS_DIR / f"{name}.yaml")
    validate_rubric(name, rubric)
    return rubric


def validate_rubric(name: str, rubric: dict[str, Any]) -> None:
    items = rubric.get("items")
    if not items:
        raise ValueError(f"rubric {name}: no items")
    seen = set()
    for item in items:
        for key in ("id", "description"):
            if not item.get(key):
                raise ValueError(f"rubric {name}: item missing {key}: {item}")
        if item["id"] in seen:
            raise ValueError(f"rubric {name}: duplicate item id {item['id']}")
        seen.add(item["id"])
        if item.get("type", "judgment") not in RUBRIC_TYPES:
            raise ValueError(f"rubric {name}: item {item['id']} has unknown type {item.get('type')}")
        if float(item.get("weight", 1)) <= 0:
            raise ValueError(f"rubric {name}: item {item['id']} needs a positive weight")


def validate_scenario(s: Scenario) -> None:
    ids = s.session_ids()
    if len(ids) != len(set(ids)):
        raise ValueError(f"scenario {s.name}: duplicate session ids")
    if s.ledger_from and s.ledger_from not in ids:
        raise ValueError(f"scenario {s.name}: ledger_from {s.ledger_from} is not a session")
    for sid in s.precision_sessions:
        if sid not in ids:
            raise ValueError(f"scenario {s.name}: precision session {sid} is not a session")
    for sess in s.sessions:
        load_rubric(sess.rubric)
        sess.doc_paths()
        if sess.tenant is not None and sess.tenant not in s.tenants:
            raise ValueError(f"scenario {s.name}: session {sess.id} uses unprovisioned tenant {sess.tenant}")
        if sess.user is not None and sess.user not in s.users:
            raise ValueError(f"scenario {s.name}: session {sess.id} uses unprovisioned user {sess.user}")
        for ref in sess.references:
            if not (REPO_ROOT / ref).exists():
                raise FileNotFoundError(f"scenario {s.name}: reference {ref} not found")
    for ref in [s.ledger, s.canaries, *s.references]:
        if ref and not (REPO_ROOT / ref).exists():
            raise FileNotFoundError(f"scenario {s.name}: {ref} not found")


def load_ledger(path: str | None) -> dict[str, Any] | None:
    return _read_yaml(REPO_ROOT / path) if path else None


def load_canaries(path: str | None) -> list[dict[str, Any]]:
    return (_read_yaml(REPO_ROOT / path) or {}).get("canaries", []) if path else []


def read_references(paths: list[str]) -> str:
    blocks = []
    for p in paths:
        blocks.append(f"## REFERENCE: {p}\n{(REPO_ROOT / p).read_text()}")
    return "\n\n".join(blocks)


def read_sources(paths: list[Path]) -> str:
    return "\n\n".join(f"===== SOURCE: {p.name} =====\n{p.read_text()}" for p in paths)


def load_thresholds(path: Path = THRESHOLDS_FILE) -> dict[str, Any]:
    return json.loads(path.read_text())


def thresholds_for(thresholds: dict[str, Any], scenario: str) -> dict[str, Any]:
    merged = dict(thresholds.get("default", {}))
    merged.update(thresholds.get("scenarios", {}).get(scenario, {}))
    return merged
