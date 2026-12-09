from __future__ import annotations

import json
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from frontend.api import curator_fixture as fx  # noqa: E402

PHASE_ORDER = ("light", "rem", "deep")


def args(req: Any) -> dict[str, Any]:
    if req is None:
        return {}
    out: dict[str, Any] = {}
    if isinstance(req, dict):
        for k in ("query", "params", "body", "json"):
            if isinstance(req.get(k), dict):
                out.update(req[k])
        out.update({k: v for k, v in req.items() if k not in ("query", "params", "body", "json", "headers")})
    else:
        for k in ("query", "params", "body", "json"):
            v = getattr(req, k, None)
            if callable(v):
                try:
                    v = v()
                except Exception:
                    v = None
            if isinstance(v, dict):
                out.update(v)
    for k, v in list(out.items()):
        if isinstance(v, list) and len(v) == 1:
            out[k] = v[0]
    return out


def is_fixture(a: dict[str, Any]) -> bool:
    return str(a.get("source", "")).lower() == "fixture"


def truthy(v: Any, default: bool = True) -> bool:
    if v is None:
        return default
    if isinstance(v, str):
        return v.lower() not in ("0", "false", "no", "")
    return bool(v)


def client() -> Any:
    from anthropic import Anthropic

    return Anthropic()


def guard_view(report: Any, rejected_reasons: dict[str, str] | None = None, max_loss: float = fx.MAX_LOSS) -> dict[str, Any]:
    before = report.facts_before or 0
    after = report.facts_after if report.facts_after is not None else before
    lost = max(0, before - after)
    violations = [f"{pid}: {why}" for pid, why in {**report.rejected, **(rejected_reasons or {})}.items()]
    return {
        "ok": not violations and (before == 0 or lost / before <= max_loss),
        "max_loss": max_loss, "lost": lost, "total": before, "loss": (lost / before) if before else 0.0,
        "violations": violations, "fallback_used": bool(report.fallback), "fallback_ids": list(report.fallback),
        "facts_before": report.facts_before, "facts_after": report.facts_after,
        "errors_before": report.errors_before, "errors_after": report.errors_after,
    }


def proposal_view(p: Any) -> dict[str, Any]:
    fact = p.fact
    subject = p.subject or (fact.subject if fact else None) or (p.replaces[0] if p.replaces else p.id)
    return {
        "id": p.id, "op": p.op, "phase": p.phase, "subject": subject, "status": p.status,
        "origin": p.origin, "trust": p.trust, "flags": list(p.flags), "score": p.score,
        "reason": p.reason, "rationale": p.rationale, "replaces": list(p.replaces),
        "target_path": p.target_path,
    }


def summaries_view(proposals: list[Any]) -> list[dict[str, Any]]:
    out = []
    for p in proposals:
        if p.op != "summary":
            continue
        body = (p.body or "").strip()
        lines = [ln for ln in body.splitlines() if ln.strip()]
        heading = next((ln.lstrip("# ").strip() for ln in lines if ln.startswith("#")), None)
        text = " ".join(ln for ln in lines if not ln.startswith("#"))[:280]
        out.append({"entity": heading or p.subject or p.id, "facts": len(p.evidence.get("facts", [])) if isinstance(p.evidence, dict) else 0,
                    "status": p.status, "theme": text or p.rationale, "tags": []})
    return out


def usage_view(files: dict[str, str], conn: Any | None = None, now: datetime | None = None) -> dict[str, Any]:
    from curator import usage
    import memory_facts

    now = now or datetime.now(timezone.utc)
    cfg = usage.load_config()
    own = conn is None
    conn = conn or usage.connect()
    try:
        obs = usage.observation(conn, now)
        facts, _ = memory_facts.parse_store(files)
        rows = []
        for f in facts:
            s = usage.score_fact(f, conn, now, cfg)
            rows.append({"fact_id": f.id, "subject": f.subject, "score": s["score"], "hits": s["hits"], "queries": s["queries"]})
        rows.sort(key=lambda r: -r["score"])
        cands = [{"op": p.op, "fact_id": p.fact_id, "subject": p.subject, "score": (p.evidence or {}).get("score")}
                 for p in usage.usage_proposals(facts, conn, now=now, config=cfg)]
    finally:
        if own:
            conn.close()
    ready = obs["sessions"] >= cfg["min_sessions_observed"] and obs["days"] >= cfg["min_observation_days"]
    return {"observation": {"sessions": obs["sessions"], "days": round(obs["days"], 1),
                            "min_sessions": cfg["min_sessions_observed"], "min_days": cfg["min_observation_days"]},
            "ready": ready, "top": rows[:8], "candidates": cands}


def list_snapshots(store_id: str | None = None, root: Path | None = None) -> list[dict[str, Any]]:
    from curator import safety

    base = root or safety.SNAPSHOT_DIR
    out = []
    if not base.exists():
        return out
    dirs = [base / store_id] if store_id else [d for d in sorted(base.iterdir()) if d.is_dir()]
    for d in dirs:
        for f in sorted(d.glob("*.json"), reverse=True):
            try:
                data = json.loads(f.read_text())
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(data, dict) or "files" not in data:
                continue
            out.append({"store_id": data.get("store_id", d.name), "store": (data.get("meta") or {}).get("name"),
                        "path": str(f.relative_to(ROOT)) if f.is_relative_to(ROOT) else str(f),
                        "label": data.get("label"), "created_at": data.get("created_at"), "files": len(data["files"])})
    return out


def _safe_snapshot(path: str) -> Path:
    from curator import safety

    p = (ROOT / path).resolve()
    if not p.is_relative_to(safety.SNAPSHOT_DIR.resolve()):
        raise ValueError("snapshot path must live under snapshots/")
    return p


def decide_status(io: Any, run_id: str, proposal_id: str, status: str) -> dict[str, Any]:
    from curator.staging import PROPOSALS_DIR, Proposal, STATUSES

    if status not in ("accepted", "rejected", "staged"):
        raise ValueError(f"status must be accepted, rejected or staged, got {status!r}")
    path = f"{PROPOSALS_DIR}/{run_id}/{proposal_id}.md"
    text = io.read_all(prefix=f"{PROPOSALS_DIR}/{run_id}/").get(path)
    if text is None:
        raise KeyError(f"no proposal {proposal_id} in run {run_id}")
    p = Proposal.from_markdown(text, run_id=run_id)
    p.id = proposal_id
    p.status = status
    if status == "rejected" and not p.reason:
        p.reason = "rejected by reviewer"
    io.write(path, p.to_markdown())
    return {"id": proposal_id, "status": status, "valid": status in STATUSES}


def evt(type_: str, **kw: Any) -> dict[str, Any]:
    return {"type": type_, **kw}


def fixture_run(a: dict[str, Any]) -> Iterator[dict[str, Any]]:
    b = fx.bundle()
    dry = truthy(a.get("dry_run"), True)
    delay = float(a.get("delay", 0.6))
    yield evt("start", run_id=b["run_id"], dry_run=dry, approve=a.get("approve", "auto"), source="fixture")
    for ph in b["phases"]:
        yield evt("phase", phase=ph["id"], state="running")
        time.sleep(delay)
        subset = [p for p in b["proposals"] if p["phase"] == ph["id"]]
        for p in subset:
            yield evt("proposal", proposal=p)
        state = "blocked" if ph["id"] == "deep" and b["guard"]["violations"] else "done"
        yield evt("phase", phase=ph["id"], state=state, count=len(subset))
    yield evt("guard", guard=b["guard"])
    yield evt("usage", usage=b["usage"])
    yield evt("summaries", summaries=b["summaries"])
    yield evt("done", run_id=b["run_id"], applied=0 if dry else len([p for p in b["proposals"] if p["status"] == "applied"]))


def real_guard(before: dict[str, str], proposals: list[Any], today: date, approve: str, accept: list[str], report: Any) -> dict[str, Any]:
    from copy import deepcopy

    from curator import deep, safety
    import memory_facts

    seen: list[str] = []

    def recording_guard(b: dict[str, str], a: dict[str, str], t: date) -> Any:
        v = safety.guard(b, a, t)
        seen.extend(v.violations)
        return v

    replay = deepcopy([p for p in proposals if p.phase != "deep" or p.status in ("accepted", "applied", "rejected", "staged")])
    for p in replay:
        if p.id not in accept:
            p.status = "staged"
    scratch = type(report)(run_id=report.run_id, scope=report.scope, target_store_id=report.target_store_id)
    after, _ = deep.decide(replay, before, today, approve=approve, accept=accept, report=scratch, guard=recording_guard)
    final = safety.guard(before, after, today)
    b_keys = {(f.scope, f.id) for f in memory_facts.parse_store(before)[0]}
    a_keys = {(f.scope, f.id) for f in memory_facts.parse_store(after)[0]}
    lost = len(b_keys - a_keys)
    total = len(b_keys)
    violations = list(dict.fromkeys(seen + final.violations))
    return {"ok": final.ok, "max_loss": safety.MAX_LOSS, "lost": lost, "total": total, "loss": (lost / total) if total else 0.0,
            "violations": violations, "fallback_used": bool(report.fallback), "fallback_ids": list(report.fallback),
            "facts_before": report.facts_before, "facts_after": report.facts_after,
            "errors_before": report.errors_before, "errors_after": report.errors_after}


def snapshot_files(path: str | None) -> dict[str, str] | None:
    if not path:
        return None
    try:
        return json.loads(Path(path).read_text())["files"]
    except (OSError, KeyError, json.JSONDecodeError):
        return None


def live_run(a: dict[str, Any]) -> Iterator[dict[str, Any]]:
    import queue
    import threading

    from curator.run import CuratorConfig, ensure_staging_store, resolve_target_store, run_curator
    from curator.staging import MemoryStoreIO, new_run_id

    c = client()
    prefix, scope = a.get("prefix") or "im", a.get("scope", "org")
    target = a.get("target_store_id") or resolve_target_store(c, prefix, scope, None if a.get("prefix") else load_stores())
    cfg = CuratorConfig(
        prefix=prefix, scope=scope, target_store_id=target,
        staging_store_id=a.get("staging_store_id") or ensure_staging_store(c, prefix, scope),
        run_id=a.get("run_id") or new_run_id(), today=date.fromisoformat(a["today"]) if a.get("today") else date.today(),
        session_ids=list(a.get("sessions") or []), dry_run=truthy(a.get("dry_run"), True),
        approve=a.get("approve", "auto"), accept=list(a.get("accept") or []), use_llm=truthy(a.get("use_llm"), True), verbose=False,
    )
    tio = MemoryStoreIO(c, cfg.target_store_id)
    before = tio.read_all()
    yield evt("start", run_id=cfg.run_id, dry_run=cfg.dry_run, approve=cfg.approve, source="live",
              target_store_id=cfg.target_store_id, staging_store_id=cfg.staging_store_id)
    q: queue.Queue = queue.Queue()
    out: dict[str, Any] = {}

    def on_phase(phase: str, state: str, info: dict[str, Any]) -> None:
        q.put(("phase", phase, state, info))

    def work() -> None:
        try:
            if truthy(a.get("deep_only"), False):
                from curator import deep
                from curator.run import CuratorResult

                on_phase("deep", "running", {})
                props, rep = deep.run(c, cfg, tio, MemoryStoreIO(c, cfg.staging_store_id))
                out["result"] = CuratorResult(run_id=cfg.run_id, proposals=props, report=rep)
                on_phase("deep", "done", {"proposals": props, "report": rep})
            else:
                out["result"] = run_curator(c, cfg, on_phase=on_phase)
        except BaseException as exc:
            out["error"] = exc
        q.put(None)

    threading.Thread(target=work, daemon=True).start()
    while (item := q.get()) is not None:
        _, phase, state, info = item
        props = info.get("proposals") or []
        if phase != "deep":
            for p in props:
                yield evt("proposal", proposal=proposal_view(p))
        yield evt("phase", phase=phase, state=state, **({"count": len(props)} if props else {}))
    if "error" in out:
        yield evt("error", message=str(out["error"]))
        return
    res = out["result"]
    report = res.report
    pre = snapshot_files(report.snapshot) or before
    try:
        guard = real_guard(pre, res.proposals, cfg.today, cfg.approve, cfg.accept, report)
    except Exception:
        guard = guard_view(report)
    yield evt("phase", phase="deep", state="blocked" if guard["violations"] else "done", count=len(res.proposals))
    yield evt("proposals", proposals=[proposal_view(p) for p in res.proposals])
    yield evt("guard", guard=guard)
    yield evt("summaries", summaries=summaries_view(res.proposals))
    try:
        yield evt("usage", usage=usage_view(tio.read_all()))
    except Exception as exc:
        yield evt("usage", usage=None, error=str(exc))
    yield evt("done", run_id=cfg.run_id, applied=len(report.applied), snapshot=report.snapshot)


def load_stores() -> dict[str, Any] | None:
    try:
        return json.loads((ROOT / ".stores.json").read_text())
    except (OSError, json.JSONDecodeError):
        return None


def has_live_stores() -> bool:
    return (ROOT / ".stores.json").exists() or (ROOT / ".memory_store_id").exists()


def run(req: Any) -> Iterator[dict[str, Any]]:
    a = args(req)
    try:
        yield from (fixture_run(a) if is_fixture(a) else live_run(a))
    except Exception as exc:
        yield evt("error", message=str(exc))


def get_fixture(req: Any) -> dict[str, Any]:
    return fx.bundle()


def get_config(req: Any) -> dict[str, Any]:
    return {"default_source": "live" if has_live_stores() else "fixture", "has_stores": has_live_stores()}


def get_proposals(req: Any) -> dict[str, Any]:
    a = args(req)
    if is_fixture(a):
        return {"proposals": fx.bundle()["proposals"]}
    from curator.run import ensure_staging_store
    from curator.staging import MemoryStoreIO, load_proposals

    c = client()
    sio = MemoryStoreIO(c, a.get("staging_store_id") or ensure_staging_store(c, a["prefix"], a.get("scope", "org")))
    return {"proposals": [proposal_view(p) for p in load_proposals(sio, a["run_id"], scope=a.get("scope", "org"))]}


def post_decide(req: Any) -> dict[str, Any]:
    a = args(req)
    if a.get("status") not in ("accepted", "rejected", "staged"):
        raise ValueError("status must be accepted, rejected or staged")
    return {"id": a["proposal_id"], "status": a["status"], "valid": True}


def get_snapshots(req: Any) -> dict[str, Any]:
    a = args(req)
    if is_fixture(a):
        return {"snapshots": fx.bundle()["snapshots"]}
    return {"snapshots": list_snapshots(a.get("store_id"))}


def post_restore(req: Any) -> dict[str, Any]:
    a = args(req)
    dry = truthy(a.get("dry_run"), True)
    if is_fixture(a):
        return {"plan": fx.RESTORE_PLAN, "dry_run": dry, "applied": False}
    from curator import safety

    path = _safe_snapshot(a["snapshot"])
    plan = safety.restore(client(), a["store_id"], path, dry_run=dry)
    return {"plan": plan, "dry_run": dry, "applied": not dry}


def get_usage(req: Any) -> dict[str, Any]:
    a = args(req)
    if is_fixture(a):
        return fx.bundle()["usage"]
    from curator.run import resolve_target_store
    from curator.staging import MemoryStoreIO

    c = client()
    target = a.get("target_store_id") or resolve_target_store(c, a["prefix"], a.get("scope", "org"))
    return usage_view(MemoryStoreIO(c, target).read_all())


ROUTES = {
    "GET /api/curator/fixture": get_fixture,
    "GET /api/curator/config": get_config,
    "POST /api/curator/run": run,
    "GET /api/curator/proposals": get_proposals,
    "POST /api/curator/decide": post_decide,
    "GET /api/curator/snapshots": get_snapshots,
    "POST /api/curator/restore": post_restore,
    "GET /api/curator/usage": get_usage,
}
