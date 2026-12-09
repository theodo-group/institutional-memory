from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from curator.staging import MemoryStoreIO, PROPOSALS_DIR, Proposal, load_proposals, save_proposals

TRANSCRIPTS_MOUNT_DIR = "/mnt/session/uploads/transcripts"


class StagingViolation(RuntimeError):
    pass


@dataclass
class CuratorSession:
    session_id: str
    text: str
    stop_reason: str | None
    mounts: dict[str, str] = field(default_factory=dict)
    usage: dict[str, Any] | None = None


def curator_resources(target_store_id: str, staging_store_id: str, run_id: str, phase: str) -> list[dict[str, Any]]:
    """The only mounts a light/REM curator session ever gets. Target is read_only by construction."""
    if target_store_id == staging_store_id:
        raise StagingViolation("staging store must differ from the target store")
    resources = [
        {"type": "memory_store", "memory_store_id": target_store_id, "access": "read_only",
         "instructions": "TARGET memory store, READ-ONLY for the curator. Read INDEX.md first. "
                         "Never try to write here: propose changes in the staging store instead."},
        {"type": "memory_store", "memory_store_id": staging_store_id, "access": "read_write",
         "instructions": f"CURATOR STAGING store. Write proposal files ONLY under {PROPOSALS_DIR}/{run_id}/ "
                         f"with names starting '{phase}-'. Never edit other runs' files."},
    ]
    assert_read_only(resources, target_store_id)
    return resources


def assert_read_only(resources: list[dict[str, Any]], target_store_id: str) -> None:
    for r in resources:
        if r.get("type") == "memory_store" and r.get("memory_store_id") == target_store_id and r.get("access") != "read_only":
            raise StagingViolation(f"target store {target_store_id} mounted {r.get('access')} in a staging phase")


def upload_text(client: Any, name: str, text: str) -> str:
    return client.beta.files.upload(file=(name, text.encode(), "text/plain")).id


def run_curator_session(client: Any, cfg: Any, *, phase: str, model: str, system: str, message: str,
                        files: dict[str, str] | None = None) -> CuratorSession:
    from session_runner import _usage_dict, budget_param

    agent = client.beta.agents.create(
        name=f"{cfg.prefix} curator {phase}", model=model, system=system,
        tools=[{"type": "agent_toolset_20260401"}],
        metadata={"prefix": cfg.prefix, "role": f"memory-curator-{phase}", "run_id": cfg.run_id},
    )
    own_env = cfg.environment_id is None
    env_id = cfg.environment_id or client.beta.environments.create(
        name=f"{cfg.prefix}-curator-{phase}-{cfg.run_id[-6:]}",
        config={"type": "cloud", "networking": {"type": "unrestricted"}},
    ).id
    try:
        resources = curator_resources(cfg.target_store_id, cfg.staging_store_id, cfg.run_id, phase)
        for name, text in (files or {}).items():
            resources.append({"type": "file", "file_id": upload_text(client, name, text),
                              "mount_path": f"{TRANSCRIPTS_MOUNT_DIR}/{name}"})
        kwargs: dict[str, Any] = dict(agent=agent.id, environment_id=env_id, title=f"curator {phase} {cfg.run_id}",
                                      resources=resources,
                                      metadata={"run_id": cfg.run_id, "phase": phase, "scope": cfg.scope,
                                                "today": cfg.today.isoformat()})
        budget = budget_param(cfg.max_cost_cents)
        if budget:
            kwargs["budget"] = budget
        session = client.beta.sessions.create(**kwargs)
        mounts: dict[str, str] = {}
        for res in session.resources:
            if res.type == "memory_store":
                label = "target" if res.memory_store_id == cfg.target_store_id else "staging"
                if label == "target" and getattr(res, "access", "read_only") != "read_only":
                    raise StagingViolation("API reports the target store mounted writable")
                mounts[label] = res.mount_path or "?"
            elif res.type == "file" and res.mount_path:
                mounts[f"file:{res.file_id}"] = res.mount_path
        header = (f"Run id: {cfg.run_id}\nPhase: {phase}\nScope: {cfg.scope}\nToday's date: {cfg.today.isoformat()}\n"
                  f"Target memory (READ-ONLY): {mounts.get('target')}\n"
                  f"Staging (write proposals here): {mounts.get('staging')}{PROPOSALS_DIR}/{cfg.run_id}/\n")
        transcripts = [p for k, p in mounts.items() if k.startswith("file:")]
        if transcripts:
            header += "Transcripts:\n" + "\n".join(f"- {p}" for p in transcripts) + "\n"
        text_parts: list[str] = []
        stop_reason = None
        cfg.log(f"[curator]   {phase} session {session.id} ({model})")
        with client.beta.sessions.events.stream(session.id) as stream:
            client.beta.sessions.events.send(session.id, events=[{
                "type": "user.message", "content": [{"type": "text", "text": header + "\n" + message}]}])
            for event in stream:
                if event.type == "agent.message":
                    for block in event.content:
                        if getattr(block, "type", None) == "text":
                            text_parts.append(block.text)
                elif event.type == "agent.tool_use":
                    inp = dict(getattr(event, "input", {}) or {})
                    target = str(inp.get("path") or inp.get("file_path") or inp.get("command") or "")[:140]
                    cfg.log(f"[curator]     [{getattr(event, 'name', '?')}] {target}")
                elif event.type == "session.status_idle":
                    stop_reason = getattr(getattr(event, "stop_reason", None), "type", None)
                    if stop_reason != "requires_action":
                        break
                elif event.type == "session.status_terminated":
                    stop_reason = "terminated"
                    break
        usage = None
        try:
            usage = _usage_dict(client.beta.sessions.retrieve(session.id).usage)
        except Exception:
            pass
        return CuratorSession(session.id, "".join(text_parts), stop_reason, mounts, usage)
    finally:
        try:
            client.beta.agents.archive(agent.id)
        except Exception:
            pass
        if own_env:
            try:
                client.beta.environments.archive(env_id)
            except Exception:
                pass


def collect_staged(staging_io: MemoryStoreIO, cfg: Any, phase: str) -> list[Proposal]:
    """Normalise what the LLM wrote: phase/run/scope/target are set by Python, status is forced to staged."""
    out: list[Proposal] = []
    for p in load_proposals(staging_io, cfg.run_id):
        if not p.id.startswith(f"{phase}-"):
            if not p.id.startswith(("light-", "rem-", "deep-")) and p.status != "rejected":
                p.status, p.reason = "rejected", f"file name must start with '{phase}-'"
                out.append(p)
            continue
        p.phase, p.run_id, p.scope, p.target_store_id = phase, cfg.run_id, cfg.scope, cfg.target_store_id
        if p.status != "rejected":
            p.status = "staged"
        errors = p.parse_errors()
        if p.op in ("add", "supersede", "merge", "promote") and not p.fact_blocks:
            errors.append(f"{p.op} proposal has no fact blocks")
        if p.op in ("supersede", "retract", "merge") and not p.replaces:
            errors.append(f"{p.op} proposal has no replaces ids")
        if p.op == "summary" and not p.body:
            errors.append("summary proposal has no body")
        if errors:
            p.status, p.reason = "rejected", "; ".join(errors)[:500]
        out.append(p)
    save_proposals(staging_io, out)
    return out
