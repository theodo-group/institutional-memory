from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from memory_facts import Fact, _iter_blocks, parse_store, render_fact, validate

MAX_LOSS = 0.25
_TRANSITION_FIELDS = ("status", "valid_until", "superseded_by", "note", "conflict_with", "trust")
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

    b_by = {_key(f): f for f in b_facts}
    frozen = [k for k in Fact.__dataclass_fields__ if k not in _TRANSITION_FIELDS and k not in ("path", "line")]
    for f in a_facts:
        old = b_by.get(_key(f))
        if old is None:
            continue
        changed = [k for k in frozen if getattr(old, k) != getattr(f, k)]
        if old.trust and not f.trust:
            violations.append(f"fact {f.id!r} lost its trust marking")
        if changed:
            violations.append(f"fact {f.id!r} rewritten in place (immutable fields changed: {changed})")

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

    new_facts = [pf for pf in p_facts if _key(pf) not in existing]
    transitions = [(existing[_key(pf)], pf) for pf in p_facts if _key(pf) in existing and _is_transition(existing[_key(pf)], pf)]

    groups: list[tuple[list[Fact], list[tuple[Fact, Fact]]]] = []
    used: set[tuple[str, str]] = set()
    for old, pf in transitions:
        linked = [nf for nf in new_facts if nf.id == pf.superseded_by and nf.scope == pf.scope]
        used.update(_key(nf) for nf in linked)
        groups.append((linked, [(old, pf)]))
    for nf in new_facts:
        if _key(nf) not in used:
            groups.append(([nf], []))

    def stats(files: dict[str, str]) -> tuple[int, int]:
        facts, perr = parse_store(files)
        return _errors(facts, today), len(perr)

    for adds, trans in groups:
        trial = dict(result)
        for old, pf in trans:
            live = {_key(f): f for f in parse_store(trial)[0]}.get(_key(old))
            if live is None:
                continue
            trial[live.path] = _replace_block(trial[live.path], live, render_fact(pf))
        for nf in adds:
            text = trial.get(nf.path, "")
            sep = "" if not text else ("\n" if text.endswith("\n") else "\n\n")
            trial[nf.path] = f"{text}{sep}{render_fact(nf)}\n"
        e0, p0 = stats(result)
        e1, p1 = stats(trial)
        if e1 <= e0 and p1 <= p0:
            result = trial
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

    payload = json.loads(Path(snapshot_path).read_text())
    # WARNING: restoring another store's snapshot would copy one scope's facts into another
    # (e.g. org or tenant A into tenant B) and delete that store's own files.
    if payload.get("store_id") != store_id:
        raise ValueError(f"snapshot belongs to store {payload.get('store_id')!r}, refusing to restore it into {store_id!r}")
    target = payload["files"]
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
