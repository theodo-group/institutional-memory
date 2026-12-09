from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from memory_facts import Fact, _iter_blocks, parse_store, render_fact, validate

MAX_LOSS = 0.25
SNAPSHOT_DIR = Path(__file__).resolve().parent.parent / "snapshots"


@dataclass
class GuardResult:
    ok: bool
    violations: list[str] = field(default_factory=list)


def _key(f: Fact) -> tuple[str, str]:
    return (f.scope, f.id)


def _errors(facts: list[Fact], today: date) -> int:
    return sum(1 for i in validate(facts, today) if i.severity == "error")


def guard(
    before: dict[str, str], after: dict[str, str], today: date, max_loss: float = MAX_LOSS
) -> GuardResult:
    b_facts, b_perr = parse_store(before)
    a_facts, a_perr = parse_store(after)
    violations: list[str] = []

    b_keys = {_key(f) for f in b_facts}
    a_keys = {_key(f) for f in a_facts}
    lost = sorted(b_keys - a_keys)
    if lost:
        violations.append(f"{len(lost)} fact(s) deleted outright (facts are never deleted): {[k[1] for k in lost]}")
    if b_keys and len(lost) / len(b_keys) > max_loss:
        violations.append(f"fact loss {len(lost)}/{len(b_keys)} exceeds MAX_LOSS {max_loss:.0%}")

    b_src = {f.source for f in b_facts if f.source}
    a_src = {f.source for f in a_facts if f.source}
    dropped = sorted(b_src - a_src)
    if dropped:
        violations.append(f"source reference(s) dropped: {dropped}")

    be, ae = _errors(b_facts, today), _errors(a_facts, today)
    if ae > be:
        violations.append(f"validate() errors increased {be} -> {ae}")
    if len(a_perr) > len(b_perr):
        violations.append(f"parse errors increased {len(b_perr)} -> {len(a_perr)}")

    return GuardResult(ok=not violations, violations=violations)


def _get(p: Any, name: str) -> Any:
    return p.get(name) if isinstance(p, dict) else getattr(p, name, None)


def simulate(before: dict[str, str], proposals: list[Any]) -> dict[str, str]:
    """Each proposal has `path` and full new `content`; content None deletes the file."""
    after = dict(before)
    for p in proposals:
        path, content = _get(p, "path"), _get(p, "content")
        if content is None:
            after.pop(path, None)
        else:
            after[path] = content
    return after


def _block_spans(text: str) -> dict[int, int]:
    return {b.line: b.line + len(b.lines) + 1 for b in _iter_blocks("", text) if b.terminated}


def _replace_block(text: str, fact: Fact, new_block: str) -> str:
    spans = _block_spans(text)
    start = fact.line
    if start not in spans:
        return text
    lines = text.split("\n")
    lines[start - 1 : spans[start]] = new_block.split("\n")
    return "\n".join(lines)


_TRANSITION_FIELDS = ("status", "valid_until", "superseded_by", "note", "conflict_with")


def _is_transition(old: Fact, new: Fact) -> bool:
    if old.status == new.status and all(getattr(old, k) == getattr(new, k) for k in _TRANSITION_FIELDS):
        return False
    frozen = [k for k in Fact.__dataclass_fields__ if k not in _TRANSITION_FIELDS and k not in ("path", "line")]
    return all(getattr(old, k) == getattr(new, k) for k in frozen) and old.status == "active"


def append_only_fallback(before: dict[str, str], proposed_after: dict[str, str], today: date | None = None) -> dict[str, str]:
    today = today or date.today()
    result = dict(before)
    b_facts, _ = parse_store(before)
    p_facts, _ = parse_store(proposed_after)
    existing = {_key(f): f for f in b_facts}

    def current_errors() -> int:
        facts, _ = parse_store(result)
        return _errors(facts, today)

    def attempt(path: str, new_text: str) -> bool:
        old_text = result.get(path)
        base_errors = current_errors()
        base_perr = len(parse_store(result)[1])
        result[path] = new_text
        facts, perr = parse_store(result)
        if _errors(facts, today) > base_errors or len(perr) > base_perr:
            if old_text is None:
                del result[path]
            else:
                result[path] = old_text
            return False
        return True

    for pf in p_facts:
        old = existing.get(_key(pf))
        if old is None:
            text = result.get(pf.path, "")
            sep = "" if not text else ("\n" if text.endswith("\n") else "\n\n")
            if attempt(pf.path, f"{text}{sep}{render_fact(pf)}\n"):
                existing[_key(pf)] = pf
        elif _is_transition(old, pf):
            live = {_key(f): f for f in parse_store(result)[0]}[_key(old)]
            if attempt(live.path, _replace_block(result[live.path], live, render_fact(pf))):
                existing[_key(pf)] = pf
    return result


def _store_meta(client: Any, store_id: str) -> dict[str, Any]:
    try:
        s = client.beta.memory_stores.retrieve(store_id)
        return {"name": getattr(s, "name", None)}
    except Exception:
        return {}


def snapshot(client: Any, store_id: str, label: str, root: Path | None = None) -> Path:
    from session_runner import fetch_store

    files = fetch_store(client, store_id)
    now = datetime.now(timezone.utc)
    safe = "".join(c if c.isalnum() or c in "-_." else "-" for c in label)
    path = (root or SNAPSHOT_DIR) / store_id / f"{now.strftime('%Y%m%dT%H%M%S%fZ')}-{safe}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "store_id": store_id,
        "label": label,
        "created_at": now.isoformat(),
        "meta": _store_meta(client, store_id),
        "files": files,
    }
    path.write_text(json.dumps(payload, indent=2, sort_keys=True))
    return path


def restore(client: Any, store_id: str, snapshot_path: str | Path, dry_run: bool = True) -> dict[str, list[str]]:
    from session_runner import fetch_store

    target = json.loads(Path(snapshot_path).read_text())["files"]
    current = fetch_store(client, store_id)
    plan = {
        "create": sorted(set(target) - set(current)),
        "update": sorted(p for p in target if p in current and target[p] != current[p]),
        "delete": sorted(set(current) - set(target)),
    }
    if dry_run:
        return plan
    mem = client.beta.memory_stores.memories
    ids = {item.path: item.id for item in mem.list(store_id, path_prefix="/", view="basic", limit=20)}
    for p in plan["create"]:
        mem.create(store_id, path=p, content=target[p])
    for p in plan["update"]:
        mem.update(ids[p], memory_store_id=store_id, content=target[p])
    for p in plan["delete"]:
        mem.delete(ids[p], memory_store_id=store_id)
    return plan
