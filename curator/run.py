from __future__ import annotations

import argparse
import os
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Callable

from curator.staging import ApplyReport, MemoryStoreIO, Proposal, new_run_id, staging_store_name

LIGHT_MODEL = os.environ.get("CURATOR_LIGHT_MODEL", "claude-haiku-4-5")
REM_MODEL = os.environ.get("CURATOR_REM_MODEL", "claude-sonnet-5-5")


@dataclass
class CuratorConfig:
    prefix: str
    scope: str
    target_store_id: str
    staging_store_id: str
    run_id: str
    today: date
    session_ids: list[str] = field(default_factory=list)
    dry_run: bool = False
    approve: str = "auto"
    accept: list[str] = field(default_factory=list)
    light_model: str = LIGHT_MODEL
    rem_model: str = REM_MODEL
    use_llm: bool = True
    environment_id: str | None = None
    max_cost_cents: int = 100
    verbose: bool = True

    def log(self, msg: str) -> None:
        if self.verbose:
            print(msg, flush=True)


@dataclass
class CuratorResult:
    run_id: str
    proposals: list[Proposal]
    report: ApplyReport
    sessions: dict[str, str] = field(default_factory=dict)


def parse_scope(scope: str) -> tuple[str, str | None]:
    if scope == "org":
        return "org", None
    kind, _, ident = scope.partition(":")
    if kind not in ("tenant", "user") or not ident:
        raise ValueError(f"scope must be org, tenant:<id> or user:<id>, got {scope!r}")
    return kind, ident


def resolve_target_store(client: Any, prefix: str, scope: str, stores: dict[str, Any] | None = None) -> str:
    from session_runner import store_name

    kind, ident = parse_scope(scope)
    if stores:
        if kind == "org":
            return stores["org"]
        return stores[f"{kind}s"][ident]
    wanted = store_name(prefix, kind, ident)
    for s in client.beta.memory_stores.list(limit=100):
        if getattr(s, "name", None) == wanted and not getattr(s, "archived_at", None):
            return s.id
    raise SystemExit(f"No memory store named {wanted!r}")


def ensure_staging_store(client: Any, prefix: str, scope: str) -> str:
    name = staging_store_name(prefix, scope)
    for s in client.beta.memory_stores.list(limit=100):
        if getattr(s, "name", None) == name and not getattr(s, "archived_at", None):
            return s.id
    store = client.beta.memory_stores.create(
        name=name,
        description=f"Curator staging for {prefix} {scope}: proposals, snapshots and apply reports. Never mounted into Q&A sessions.",
        metadata={"prefix": prefix, "scope": "staging", "target_scope": scope},
    )
    return store.id


def run_curator(client: Any, cfg: CuratorConfig, on_phase: Callable[[str, str, dict[str, Any]], None] | None = None) -> CuratorResult:
    from curator import deep, light, rem

    def emit(phase: str, state: str, **info: Any) -> None:
        if on_phase:
            on_phase(phase, state, info)

    target_io = MemoryStoreIO(client, cfg.target_store_id)
    staging_io = MemoryStoreIO(client, cfg.staging_store_id)
    sessions: dict[str, str] = {}

    cfg.log(f"[curator] run {cfg.run_id} scope={cfg.scope} target={cfg.target_store_id} staging={cfg.staging_store_id}")
    cfg.log("[curator] LIGHT: dedupe + candidate extraction (target mounted read_only)")
    emit("light", "running")
    light_out = light.run(client, cfg, target_io, staging_io)
    emit("light", "done", proposals=light_out["proposals"])
    sessions.update(light_out.get("sessions", {}))
    cfg.log(f"[curator]   staged {len(light_out['proposals'])} light proposal(s)")

    cfg.log("[curator] REM: per-entity theme summaries (target mounted read_only)")
    emit("rem", "running")
    rem_out = rem.run(client, cfg, target_io, staging_io)
    emit("rem", "done", proposals=rem_out["proposals"])
    sessions.update(rem_out.get("sessions", {}))
    cfg.log(f"[curator]   staged {len(rem_out['proposals'])} rem proposal(s)")

    cfg.log("[curator] DEEP: guard + apply accepted proposals (Python is the only writer)")
    emit("deep", "running")
    proposals, report = deep.run(client, cfg, target_io, staging_io)
    emit("deep", "done", proposals=proposals, report=report)
    cfg.log(report.to_markdown())
    return CuratorResult(run_id=cfg.run_id, proposals=proposals, report=report, sessions=sessions)


def main(argv: list[str] | None = None) -> CuratorResult:
    from anthropic import Anthropic

    parser = argparse.ArgumentParser(description="Phased memory curator: light -> rem -> deep")
    parser.add_argument("--prefix", required=True, help="store name prefix, e.g. institutional-memory or imcur")
    parser.add_argument("--scope", default="org", help="org | tenant:<id> | user:<id>")
    parser.add_argument("--sessions", nargs="*", default=[], help="session ids whose transcripts feed the light pass")
    parser.add_argument("--target-store-id", help="override target store lookup by name")
    parser.add_argument("--environment-id", help="reuse an environment for the curator sessions")
    parser.add_argument("--dry-run", action="store_true", help="stage and guard, but write nothing to the target store")
    parser.add_argument("--approve", choices=("auto", "manual"), default="auto",
                        help="auto: gates + guard decide; manual: only apply the ids passed with --accept")
    parser.add_argument("--accept", nargs="*", default=[],
                        help="proposal ids a human approved (bypasses needs-review, never the guard)")
    parser.add_argument("--run-id", help="resume an existing run (skips light/rem if --deep-only)")
    parser.add_argument("--deep-only", action="store_true", help="only run the deep pass on an existing --run-id")
    parser.add_argument("--no-llm", action="store_true", help="deterministic passes only (no curator sessions)")
    parser.add_argument("--light-model", default=LIGHT_MODEL)
    parser.add_argument("--rem-model", default=REM_MODEL)
    parser.add_argument("--max-cost-cents", type=int, default=100)
    parser.add_argument("--today", type=date.fromisoformat, default=None)
    args = parser.parse_args(argv)

    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise SystemExit("Set ANTHROPIC_API_KEY before running.")
    client = Anthropic()
    target = args.target_store_id or resolve_target_store(client, args.prefix, args.scope)
    cfg = CuratorConfig(
        prefix=args.prefix, scope=args.scope, target_store_id=target,
        staging_store_id=ensure_staging_store(client, args.prefix, args.scope),
        run_id=args.run_id or new_run_id(), today=args.today or date.today(),
        session_ids=args.sessions, dry_run=args.dry_run, approve=args.approve, accept=args.accept,
        light_model=args.light_model, rem_model=args.rem_model, use_llm=not args.no_llm,
        environment_id=args.environment_id, max_cost_cents=args.max_cost_cents,
    )
    if args.deep_only:
        from curator import deep

        proposals, report = deep.run(client, cfg, MemoryStoreIO(client, target), MemoryStoreIO(client, cfg.staging_store_id))
        print(report.to_markdown())
        return CuratorResult(run_id=cfg.run_id, proposals=proposals, report=report)
    return run_curator(client, cfg)


if __name__ == "__main__":
    main()
