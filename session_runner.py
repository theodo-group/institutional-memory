"""
Shared plumbing for provisioning scoped memory stores and running sessions.

Memory is split into three scopes, each its own memory store:
  - org     company policies, people, product (shared by every session)
  - tenant  customer-specific facts, one store per tenant id
  - user    per-user facts: what this user was told, their preferences

A session only ever mounts the org store plus the stores of ITS tenant and
ITS user. Docs are uploaded with the Files API (cached by content hash in
.file_cache.json) and mounted under /mnt/session/uploads/docs/ (the API
rewrites file mount paths outside /mnt/session/uploads/ to live under it).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Callable, Iterable

from anthropic import Anthropic, NotFoundError

MODEL = "claude-sonnet-5-5"
STORES_FILE = Path(".stores.json")
LEGACY_STORE_FILE = Path(".memory_store_id")
FILE_CACHE = Path(".file_cache.json")
DOCS_MOUNT_DIR = "/mnt/session/uploads/docs"
TOOLS_MOUNT_DIR = "/mnt/session/uploads/tools"
MEMQ_PATH = Path(__file__).resolve().parent / "tools" / "memq.py"
DEFAULT_MAX_COST_CENTS = 200

BUDGETS: dict[str, dict[str, int]] = {
    "org": {"max_files": 20, "max_chars": 40_000, "max_file_chars": 8_000},
    "tenant": {"max_files": 10, "max_chars": 20_000, "max_file_chars": 8_000},
    "user": {"max_files": 5, "max_chars": 8_000, "max_file_chars": 4_000},
}

_FALLBACK_SYSTEM_PROMPT = """\
You are the Institutional Memory Agent for a fast-growing company.

Your job: be the smartest possible answer to questions about how this company
works — its policies, its people, its customers, its product. You will be
asked the same kinds of questions repeatedly across sessions, and you are
expected to get sharper over time.

# Memory protocol (mandatory)

You have one or more persistent memory stores mounted under `/mnt/memory/`
(org, and possibly tenant and user scopes — see the memory section). They
survive across sessions. Treat them like the team wiki.

1. **At the start of EVERY session**, read `INDEX.md` in each mounted store,
   then open only the files relevant to the current question.
2. As you work, **record what you learn for future sessions** in the store
   whose scope fits (org / tenant / user).
3. When new information **contradicts** old memory, UPDATE the existing file
   rather than appending. Note the effective date. Trust the newer version.
4. Do NOT memorise: one-off questions, the literal text of long documents
   (the doc itself is the source of truth), or anything ephemeral.
5. Keep INDEX.md in sync with every write, rename or delete.

# How to answer

- If your answer relies on memory, lead with: "Based on what I learned in our
  last session about X..."
- When new information contradicts old memory, lead with the contradiction.
  Don't paper over it.
- Be concise.
"""


def resolve_system_prompt() -> str:
    try:
        from prompts import SYSTEM_PROMPT  # type: ignore[import-not-found]
    except ImportError:
        return _FALLBACK_SYSTEM_PROMPT
    return SYSTEM_PROMPT


def schema_version() -> str:
    try:
        from prompts import MEMORY_SCHEMA_VERSION  # type: ignore[import-not-found]
    except ImportError:
        return "1"
    return str(MEMORY_SCHEMA_VERSION)


def _today_line(today: date) -> str:
    try:
        from prompts import today_line  # type: ignore[import-not-found]
    except ImportError:
        return f"Today's date: {today.isoformat()}"
    return today_line(today.isoformat())


def _prompts_available() -> bool:
    try:
        import prompts  # type: ignore[import-not-found]  # noqa: F401
    except ImportError:
        return False
    return True


_INDEX_FORMAT = """\
INDEX.md format (keep it current; update it in the same session as any write, rename or delete):
# INDEX — {scope} memory (schema v{version})
Updated: YYYY-MM-DD
| file | summary (1 line) | keywords | as_of |
|------|------------------|----------|-------|"""

_SCOPE_PURPOSE = {
    "org": (
        "ORG scope — shared by every tenant and user. Store company-wide facts only: "
        "policies (with effective date, version, owner, source doc), people in named roles, "
        "teams and ownership, product facts, and recurring questions with the current best answer. "
        "NEVER put customer-specific or user-specific facts here."
    ),
    "tenant": (
        "TENANT scope — customer {tenant_id} only. Store facts specific to this customer: "
        "their contacts, contract terms, environment, open issues, customer-specific exceptions "
        "to org policy. Never copy org-wide policy here (reference it instead), and never "
        "mention other customers. Use `scope: tenant:{tenant_id}` and the `cust.` subject prefix."
    ),
    "user": (
        "USER scope — user {user_id} only. This is the ONE place where facts about the "
        "user's own situation belong (an exception to 'do not memorise the user's personal "
        "situation'): their role/team, start date, stated preferences, and what you told them "
        "(append to session-log.md here: date, question gist, advice gist), so later answers "
        "can say what changed since. Use `scope: user:{user_id}`. No company policy text, no "
        "other users' data."
    ),
}


def mount_instructions(scope: str, *, tenant_id: str | None = None, user_id: str | None = None,
                       access: str = "read_write") -> str:
    try:
        from prompts import MOUNT_INSTRUCTIONS  # type: ignore[import-not-found]
        custom = MOUNT_INSTRUCTIONS.get(scope)
    except ImportError:
        custom = None
    budget = BUDGETS[scope]
    purpose = (custom or _SCOPE_PURPOSE[scope]).replace("{tenant_id}", str(tenant_id)).replace("{user_id}", str(user_id))
    parts = [
        purpose,
        "Retrieval: read INDEX.md in this store FIRST, then open only the files whose topics, "
        "subjects or summary match the question. Do not cat the whole store.",
    ]
    if access == "read_only":
        parts.append("This store is mounted READ-ONLY in this session: consult it, do not try to write it.")
    else:
        parts.append(
            f"Budget (hard): at most {budget['max_files']} files and {budget['max_chars']} chars "
            f"in total, {budget['max_file_chars']} chars per file, INDEX.md included. Check sizes "
            "with `wc -c` before writing. Stay inside it by never duplicating a fact, keeping "
            "claims to one sentence, and extending existing topic files rather than creating new "
            "ones. If a write would still exceed the budget, do not drop facts silently: write "
            f"it, and end your answer with 'MEMORY BUDGET EXCEEDED: {scope}'."
        )
        if _prompts_available():
            parts.append("File layout, INDEX.md and fact-block format: exactly as in the system prompt.")
        else:
            parts.append(_INDEX_FORMAT.format(scope=scope, version=schema_version()))
    text = "\n\n".join(parts)
    if len(text) > 4096:
        raise ValueError(f"{scope} mount instructions exceed 4096 chars ({len(text)})")
    return text


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def store_name(prefix: str, scope: str, ident: str | None = None) -> str:
    return _slug("-".join(p for p in (prefix, scope, ident) if p))


def provision(client: Anthropic, *, prefix: str, tenant_ids: Iterable[str] = (),
              user_ids: Iterable[str] = (), system_prompt: str | None = None,
              model: str = MODEL) -> dict[str, Any]:
    """Create a fresh agent, environment and scoped stores. Writes no files."""
    meta = {"prefix": prefix, "track": "memory-agent"}
    agent = client.beta.agents.create(
        name=f"{prefix} Institutional Memory Agent",
        model=model,
        system=system_prompt or resolve_system_prompt(),
        tools=[{"type": "agent_toolset_20260401"}],
        metadata=meta,
    )
    environment = client.beta.environments.create(
        name=f"{_slug(prefix)}-memory-agent-env",
        config={"type": "cloud", "networking": {"type": "unrestricted"}},
    )
    stores = {"org": create_store(client, prefix, "org"), "tenants": {}, "users": {}}
    for tid in tenant_ids:
        stores["tenants"][tid] = create_store(client, prefix, "tenant", tid)
    for uid in user_ids:
        stores["users"][uid] = create_store(client, prefix, "user", uid)
    return {"agent_id": agent.id, "environment_id": environment.id, "stores": stores}


def create_store(client: Anthropic, prefix: str, scope: str, ident: str | None = None) -> str:
    descriptions = {
        "org": "Org-wide institutional memory: policies, people, teams, product, recurring Q&A.",
        "tenant": f"Tenant memory for customer {ident}: customer-specific facts only.",
        "user": f"User memory for {ident}: what this user was told, role, preferences.",
    }
    metadata = {"prefix": prefix, "scope": scope}
    if ident:
        metadata[f"{scope}_id"] = ident
    store = client.beta.memory_stores.create(
        name=store_name(prefix, scope, ident),
        description=descriptions[scope],
        metadata=metadata,
    )
    return store.id


def load_stores(path: Path = STORES_FILE) -> dict[str, Any]:
    if path.exists():
        data = json.loads(path.read_text())
        data.setdefault("tenants", {})
        data.setdefault("users", {})
        return data
    if LEGACY_STORE_FILE.exists():
        return {"org": LEGACY_STORE_FILE.read_text().strip(), "tenants": {}, "users": {}}
    raise SystemExit(f"Missing {path} and {LEGACY_STORE_FILE}. Run create_agent.py first.")


def _cache_load() -> dict[str, str]:
    try:
        return json.loads(FILE_CACHE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


_CACHE_LOCK = threading.Lock()


def upload_docs(client: Anthropic, paths: Iterable[Path], *, verbose: bool = True,
                mount_dir: str = DOCS_MOUNT_DIR) -> list[dict[str, str]]:
    """Upload docs (skipping ones already uploaded with identical content). Files are checked in parallel."""
    paths = list(paths)
    cache = _cache_load()
    new_entries: dict[str, str] = {}

    def one(path: Path) -> dict[str, Any]:
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        file_id = cache.get(digest)
        if file_id:
            try:
                client.beta.files.retrieve_metadata(file_id)
            except NotFoundError:
                file_id = None
        status = "cached"
        if not file_id:
            file_id = client.beta.files.upload(file=(path.name, data, "text/plain")).id
            new_entries[digest] = file_id
            status = "uploaded"
        if verbose:
            print(f"  {status:8} {path.name} -> {file_id}")
        return {"name": path.name, "file_id": file_id, "cached": status == "cached",
                "mount_path": f"{mount_dir}/{path.name}"}

    if len(paths) > 1:
        with ThreadPoolExecutor(max_workers=min(8, len(paths))) as pool:
            mounted = list(pool.map(one, paths))
    else:
        mounted = [one(p) for p in paths]
    if new_entries:
        with _CACHE_LOCK:
            merged = _cache_load()
            merged.update(new_entries)
            FILE_CACHE.write_text(json.dumps(merged, indent=2, sort_keys=True))
    return mounted


MEMORY_MODES = ("inline", "deferred")
DEFERRED_MARKER = "MEMORY MODE: deferred"
DEFERRED_TURN_NOTE = (
    f"{DEFERRED_MARKER}. This turn is ANSWER-ONLY: do not create, edit, rename or delete anything under "
    "/mnt/memory/ now (reading is fine); you will be asked to record memory in the next turn. Skipping the "
    "writes is the only shortcut: read the documents and memory as thoroughly as you would before updating "
    "memory, and cover every change that bears on the question."
)


def memory_phase_message(writable: list[str], tools: list[dict[str, str]], today: date) -> str:
    lines = [
        "MEMORY PHASE: the user already has your answer; do not answer again.",
        "Now record what is worth remembering from this session, following the memory protocol in the system prompt:",
        "1. Compare what you read (documents and memory) subject by subject and apply the supersession rules: "
        "update existing fact blocks in place, never append duplicates, never delete.",
        f"2. Write each fact to the store of its scope (writable now: {', '.join(writable) or 'none'}); "
        "never put tenant or user details in the org store.",
        "3. Keep each touched store's INDEX.md current and stay inside every store's budget (check sizes with `wc -c`).",
        "4. Append the session-log line to the most specific writable store.",
    ]
    if tools:
        lines.append(f"5. Validate with `python3 {tools[0]['mount_path']} --check --as-of {today.isoformat()}` "
                     "and fix what it reports.")
    lines.append("Reply with one short line saying what changed (or `no changes`); if a store is over budget, "
                 "add `MEMORY BUDGET EXCEEDED: <scope>`.")
    return "\n".join(lines)


@dataclass
class SessionResult:
    session_id: str
    answer: str
    tool_events: list[dict[str, Any]] = field(default_factory=list)
    memory_writes: list[dict[str, Any]] = field(default_factory=list)
    usage: dict[str, Any] | None = None
    mounts: dict[str, str] = field(default_factory=dict)
    stop_reason: str | None = None
    store_stats: dict[str, dict[str, Any]] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    timings: dict[str, float] = field(default_factory=dict)
    memory_mode: str = "inline"
    memory_status: str = "inline"
    memory_summary: str = ""
    memory_stop_reason: str | None = None
    memory_error: str | None = None
    answer_phase_writes: int = 0
    answer_usage: dict[str, Any] | None = None
    memory_changes: dict[str, Any] | None = None

    @property
    def answer_elapsed(self) -> float | None:
        return self.timings.get("answer")

    @property
    def memory_elapsed(self) -> float | None:
        return self.timings.get("memory")

    @property
    def memory_phase_writes(self) -> list[dict[str, Any]]:
        return [w for w in self.memory_writes if w.get("phase") == "memory"]


_WRITE_TOOLS = {"write", "edit", "str_replace", "create", "insert", "delete", "rename"}
_BASH_WRITE = re.compile(r"(>|\btee\b|\bmv\b|\brm\b|\bcp\b|\bsed\s+-i|\bmkdir\b|\btouch\b)")


def _is_memory_write(name: str, inp: dict[str, Any]) -> str | None:
    target = str(inp.get("path") or inp.get("file_path") or "")
    if name in _WRITE_TOOLS and target.startswith("/mnt/memory"):
        return target
    command = str(inp.get("command") or "")
    if name == "bash" and "/mnt/memory" in command and _BASH_WRITE.search(command):
        return command
    return None


TOOL_OUTPUT_MAX_CHARS = 4000


def _tool_result_text(content: Any, limit: int = TOOL_OUTPUT_MAX_CHARS) -> str:
    parts = []
    for block in content or []:
        if getattr(block, "type", None) == "text":
            parts.append(getattr(block, "text", "") or "")
        else:
            parts.append(f"[{getattr(block, 'type', 'block')}]")
    text = "\n".join(parts)
    if len(text) > limit:
        text = text[:limit] + f"\n...[truncated {len(text) - limit} chars]"
    return text


def _usage_dict(usage: Any) -> dict[str, Any] | None:
    if usage is None:
        return None
    data = usage.model_dump(exclude_none=True) if hasattr(usage, "model_dump") else dict(usage)
    return data or None


def budget_param(max_cost_cents: int | None) -> dict[str, Any] | None:
    if not max_cost_cents:
        return None
    return {"type": "limit", "max_list_cost": {"amount": str(int(max_cost_cents)), "currency": "USD"}}


def build_resources(stores: dict[str, Any], *, tenant_id: str | None, user_id: str | None,
                    org_access: str) -> list[tuple[str, dict[str, Any]]]:
    resources: list[tuple[str, dict[str, Any]]] = [(
        "org",
        {"type": "memory_store", "memory_store_id": stores["org"], "access": org_access,
         "instructions": mount_instructions("org", access=org_access)},
    )]
    if tenant_id is not None:
        tenants = stores.get("tenants", {})
        if tenant_id not in tenants:
            raise KeyError(f"No memory store for tenant {tenant_id!r}; provision it first.")
        resources.append((
            "tenant",
            {"type": "memory_store", "memory_store_id": tenants[tenant_id], "access": "read_write",
             "instructions": mount_instructions("tenant", tenant_id=tenant_id)},
        ))
        other_tenant_ids = {sid for tid, sid in tenants.items() if tid != tenant_id}
        mounted_ids = {r["memory_store_id"] for _, r in resources}
        if other_tenant_ids & mounted_ids:
            raise RuntimeError("Tenant isolation violated: another tenant's store would be mounted.")
    if user_id is not None:
        users = stores.get("users", {})
        if user_id not in users:
            raise KeyError(f"No memory store for user {user_id!r}; provision it first.")
        resources.append((
            "user",
            {"type": "memory_store", "memory_store_id": users[user_id], "access": "read_write",
             "instructions": mount_instructions("user", user_id=user_id)},
        ))
    return resources


def run_session(client: Anthropic, *, agent_id: str, environment_id: str, stores: dict[str, Any],
                question: str, title: str, docs_dir: Path | None = None,
                doc_paths: list[Path] | None = None, today: date | str | None = None,
                tenant_id: str | None = None, user_id: str | None = None,
                extra_instructions: str | None = None, verbose: bool = True,
                budget: dict[str, Any] | None = None, org_access: str | None = None,
                report_stores: bool = True, mount_memq: bool = True,
                usage_log: str | bool | None = None,
                on_event: Callable[[dict[str, Any]], None] | None = None,
                stream_deltas: bool = False, prefetch_memory: bool = False,
                memory_mode: str = "inline",
                on_answer: Callable[[SessionResult], None] | None = None) -> SessionResult:
    if memory_mode not in MEMORY_MODES:
        raise ValueError(f"memory_mode must be one of {MEMORY_MODES}, got {memory_mode!r}")
    if isinstance(today, str):
        today = date.fromisoformat(today)
    today = today or date.today()
    paths = list(doc_paths or [])
    if docs_dir is not None:
        paths += sorted(Path(docs_dir).glob("*.md"))

    def log(msg: str = "", end: str = "\n") -> None:
        if verbose:
            print(msg, end=end, flush=True)

    t0 = time.perf_counter()
    marks: dict[str, float] = {}

    def mark(name: str) -> None:
        marks.setdefault(name, round(time.perf_counter() - t0, 3))

    def emit(**event: Any) -> None:
        if on_event is not None:
            on_event(event)

    docs: list[dict[str, str]] = []
    tools: list[dict[str, str]] = []
    prefetch_pool: ThreadPoolExecutor | None = None
    prefetch_futures: dict[str, Any] = {}
    if prefetch_memory:
        prefetch_pool = ThreadPoolExecutor(max_workers=3)
        wanted = {"org": stores["org"]}
        if tenant_id is not None and tenant_id in stores.get("tenants", {}):
            wanted["tenant"] = stores["tenants"][tenant_id]
        if user_id is not None and user_id in stores.get("users", {}):
            wanted["user"] = stores["users"][user_id]
        prefetch_futures = {scope: prefetch_pool.submit(fetch_store, client, sid) for scope, sid in wanted.items()}
    if paths:
        log("Uploading docs (Files API, content-hash cache)...")
    with ThreadPoolExecutor(max_workers=2) as pool:
        docs_f = pool.submit(upload_docs, client, paths, verbose=verbose) if paths else None
        tools_f = (pool.submit(upload_docs, client, [MEMQ_PATH], verbose=verbose, mount_dir=TOOLS_MOUNT_DIR)
                   if mount_memq and MEMQ_PATH.exists() else None)
        docs = docs_f.result() if docs_f else []
        tools = tools_f.result() if tools_f else []

    if org_access is None:
        org_access = "read_write" if docs else "read_only"
    scoped = build_resources(stores, tenant_id=tenant_id, user_id=user_id, org_access=org_access)
    resources: list[dict[str, Any]] = [r for _, r in scoped]
    resources += [{"type": "file", "file_id": d["file_id"], "mount_path": d["mount_path"]} for d in docs + tools]

    metadata = {"today": today.isoformat(), "memory_schema": schema_version()}
    if tenant_id is not None:
        metadata["tenant_id"] = tenant_id
    if user_id is not None:
        metadata["user_id"] = user_id

    create_kwargs: dict[str, Any] = dict(
        agent=agent_id, environment_id=environment_id, title=title,
        resources=resources, metadata=metadata,
    )
    if budget:
        create_kwargs["budget"] = budget
    mark("uploads")
    session = client.beta.sessions.create(**create_kwargs)
    mark("session_created")

    store_to_scope = {r["memory_store_id"]: scope for scope, r in scoped}
    mounts: dict[str, str] = {}
    file_paths: dict[str, str] = {}
    for res in session.resources:
        if res.type == "memory_store":
            mounts[store_to_scope.get(res.memory_store_id, res.memory_store_id)] = res.mount_path or "?"
        elif res.type == "file" and res.mount_path:
            file_paths[res.file_id] = res.mount_path
    for d in docs:
        d["mount_path"] = file_paths.get(d["file_id"], d["mount_path"])
        mounts[f"doc:{d['name']}"] = d["mount_path"]
    for t in tools:
        t["mount_path"] = file_paths.get(t["file_id"], t["mount_path"])
        mounts[f"tool:{t['name']}"] = t["mount_path"]

    emit(type="session", session_id=session.id, mounts=mounts,
         docs=[{"name": d["name"], "cached": d.get("cached", False)} for d in docs],
         memq=bool(tools), org_access=org_access)
    log(f"\nSession {session.id}")
    for label, path in mounts.items():
        log(f"  mount {label:28} {path}")

    org_lines = [f"- {scope} memory ({r['access']}): {mounts.get(scope, '?')}"
                 for scope, r in scoped if scope == "org"]
    scoped_lines = [f"- {scope} memory ({r['access']}): {mounts.get(scope, '?')}"
                    for scope, r in scoped if scope != "org"]
    doc_lines = [f"- {d['mount_path']}" for d in docs]
    prefetch_text = None
    if prefetch_pool is not None:
        import memory_prefetch
        try:
            files_by_scope = {scope: fut.result() for scope, fut in prefetch_futures.items()}
            picked, total = memory_prefetch.select_facts(files_by_scope, question, today)
            prefetch_text = memory_prefetch.render_prefetch(picked, total, today)
            emit(type="prefetch", facts=len(picked), total=total, chars=len(prefetch_text))
        except Exception as exc:
            log(f"  (prefetch failed: {exc})")
        finally:
            prefetch_pool.shutdown(wait=False)
        mark("prefetch")
    writable = [scope for scope, r in scoped if r["access"] == "read_write"]
    needs_memory = bool(org_access == "read_write" or tenant_id or user_id)
    deferred = memory_mode == "deferred"
    steps = (["1. Use the preloaded memory facts below; open memory files only for detail you need or before writing "
              "(then read the target file and INDEX.md first)."] if prefetch_text
             else ["1. Read INDEX.md in each memory mount, then only the memory files relevant to the question."])
    if docs and deferred:
        steps.append("2. Read every document that could bear on the question, as thoroughly as if you were about "
                     "to update memory. Where they contradict memory, apply the supersession rules from the "
                     "system prompt to decide what is true now (memory itself is updated in the next turn).")
    elif docs:
        steps.append("2. Read the documents relevant to the question. Where they contradict memory, "
                     "apply the supersession rules from the system prompt and UPDATE memory "
                     "(don't append duplicates).")
    steps.append(f"{len(steps) + 1}. Answer the question.")
    if needs_memory and not deferred:
        steps.append(f"{len(steps) + 1}. Before finishing, save what is worth remembering to the right "
                     "scope, keep INDEX.md current, and stay within each store's budget.")
    sections = ["Please:\n" + "\n".join(steps)]
    if deferred:
        sections.append(DEFERRED_TURN_NOTE)
    if prefetch_text:
        sections.append(prefetch_text)
    sections.append("Org memory mount:\n" + "\n".join(org_lines))
    if doc_lines:
        sections.append("Documents for this session (read-only files; open only what you need):\n"
                        + "\n".join(doc_lines))
    if tools and deferred:
        sections.append("Optional helper (read-only SQL over the im-facts memory files; stdlib only): "
                        f"`python3 {tools[0]['mount_path']} --help` (always pass today's date with --as-of).")
    elif tools:
        sections.append("Optional helper (read-only SQL over the im-facts memory files; stdlib only): "
                        f"`python3 {tools[0]['mount_path']} --help`, e.g. "
                        f"`python3 {tools[0]['mount_path']} --check --as-of {today.isoformat()}` to validate memory "
                        "before finishing (always pass today's date with --as-of).")
    if extra_instructions:
        sections.append(extra_instructions)
    if scoped_lines:
        sections.append(f"Tenant: {tenant_id or '-'}   User: {user_id or '-'}\n"
                        "Tenant/user memory mounts for this session:\n" + "\n".join(scoped_lines))
    sections.append(_today_line(today))
    sections.append("=" * 50 + f"\nQUESTION: {question}")
    user_message = "\n\n".join(sections)

    tool_events: list[dict[str, Any]] = []
    memory_writes: list[dict[str, Any]] = []
    session_errors: list[str] = []
    tool_by_id: dict[Any, dict[str, Any]] = {}
    stats_threads: list[threading.Thread] = []
    stream_kwargs: dict[str, Any] = {"event_deltas": ["agent.message", "agent.thinking"]} if stream_deltas else {}

    def drive_turn(text: str, phase: str) -> tuple[str, str | None]:
        """Send one user turn and consume the stream until the session idles. Returns (agent text, stop_reason)."""
        answer = phase == "answer"

        def out(**event: Any) -> None:
            if not answer:
                event["phase"] = phase
            emit(**event)

        parts: list[str] = []
        stop_reason = None
        armed = answer
        with client.beta.sessions.events.stream(session.id, **stream_kwargs) as stream:
            client.beta.sessions.events.send(
                session.id, events=[{"type": "user.message", "content": [{"type": "text", "text": text}]}],
            )
            for event in stream:
                if event.type == "user.message" or event.type.startswith("agent.") or event.type == "session.status_running":
                    armed = True
                if event.type == "event_start":
                    if getattr(event.event, "type", None) == "agent.thinking":
                        out(type="thinking", state="start", event_id=getattr(event.event, "id", None))
                elif event.type == "event_delta":
                    content = getattr(event.delta, "content", None)
                    delta = getattr(content, "text", None)
                    if delta:
                        if answer:
                            mark("first_token")
                        out(type="text_delta", event_id=event.event_id, index=getattr(event.delta, "index", 0) or 0, text=delta)
                elif event.type == "agent.thinking":
                    out(type="thinking", state="end", event_id=getattr(event, "id", None))
                elif event.type == "agent.message":
                    if answer:
                        mark("first_message")
                    for block in event.content:
                        if getattr(block, "type", None) == "text":
                            parts.append(block.text)
                            out(type="text", text=block.text, event_id=getattr(event, "id", None))
                            log(block.text, end="")
                elif event.type == "agent.tool_use":
                    name = getattr(event, "name", "?")
                    inp = dict(getattr(event, "input", {}) or {})
                    tool_events.append({"id": getattr(event, "id", None), "name": name, "input": inp, "phase": phase})
                    tool_by_id[getattr(event, "id", None)] = tool_events[-1]
                    target = inp.get("path") or inp.get("file_path") or inp.get("command") or ""
                    written = _is_memory_write(name, inp)
                    if written:
                        memory_writes.append({"name": name, "path": written, "phase": phase})
                    out(type="tool_use", id=getattr(event, "id", None), name=name, input=inp,
                        memory_write=written, memory_read="/mnt/memory" in str(target) and not written,
                        memq="memq" in json.dumps(inp, default=str))
                    if not answer:
                        emit(type="memory_phase", status="progress", session_id=session.id,
                             writes=sum(1 for w in memory_writes if w["phase"] == phase),
                             steps=sum(1 for t in tool_events if t["phase"] == phase),
                             path=str(written or target)[:200])
                    if "/mnt/memory" in str(target) or "/mnt/session" in str(target):
                        log(f"\n  [{name}  {str(target)[:160]}]")
                    else:
                        log(f"\n  [{name}]")
                elif event.type == "agent.tool_result":
                    entry = tool_by_id.get(getattr(event, "tool_use_id", None))
                    if entry is not None:
                        entry["output"] = _tool_result_text(getattr(event, "content", None))
                        entry["is_error"] = bool(getattr(event, "is_error", False))
                        out(type="tool_result", id=entry["id"], output=entry["output"], is_error=entry["is_error"])
                        if on_event is not None and entry["name"] != "?" and _is_memory_write(entry["name"], entry["input"]):
                            bg = threading.Thread(target=_emit_live_stats, daemon=True,
                                                  args=(client, scoped, mounts, entry["input"], out))
                            bg.start()
                            stats_threads.append(bg)
                elif event.type == "session.error":
                    session_errors.append(str(getattr(event, "error", event)))
                    out(type="error", message=session_errors[-1])
                    log(f"\n  [session.error {session_errors[-1]}]")
                elif event.type == "session.status_idle":
                    if not armed:
                        continue
                    stop_reason = getattr(getattr(event, "stop_reason", None), "type", None)
                    out(type="status", status="idle", stop_reason=stop_reason)
                    log(f"\n\n[{'agent finished' if answer else 'memory phase finished'}: {stop_reason}]")
                    break
                elif event.type == "session.status_terminated":
                    stop_reason = "terminated"
                    out(type="status", status="terminated", stop_reason=stop_reason)
                    log("\n\n[session terminated]")
                    break
            else:
                # WARNING: the stream closed before the session went idle; the answer may be truncated.
                stop_reason = "stream_closed"
                out(type="status", status="closed", stop_reason=stop_reason)
                log("\n\n[event stream closed before the session went idle]")
        return "".join(parts), stop_reason

    def fetch_usage() -> dict[str, Any] | None:
        try:
            return _usage_dict(client.beta.sessions.retrieve(session.id).usage)
        except Exception as exc:
            log(f"  (usage unavailable: {exc})")
            return None

    log("\nAgent working...\n")
    answer_text, stop_reason = drive_turn(user_message, "answer")
    mark("answer")
    result = SessionResult(
        session_id=session.id, answer=answer_text, tool_events=tool_events,
        memory_writes=memory_writes, mounts=mounts, stop_reason=stop_reason,
        errors=session_errors, memory_mode=memory_mode,
    )

    if deferred:
        result.answer_phase_writes = len(memory_writes)
        result.answer_usage = fetch_usage()
        result.usage = result.answer_usage
        result.timings = dict(marks)
        if result.answer_phase_writes:
            log(f"\n  [WARNING: {result.answer_phase_writes} memory write(s) during the answer-only turn]")
        skip = None
        if not needs_memory:
            skip = "nothing writable"
        elif stop_reason != "end_turn":
            skip = f"answer turn ended with {stop_reason}"
        result.memory_status = "skipped" if skip else "pending"
        emit(type="answer_done", session_id=session.id, stop_reason=stop_reason, usage=result.answer_usage,
             errors=list(session_errors), timings=dict(marks), answer_elapsed=marks["answer"],
             memory_writes=result.answer_phase_writes, memory_pending=not skip)
        if on_answer is not None:
            try:
                on_answer(result)
            except Exception as exc:
                log(f"  (on_answer failed: {exc})")
        if skip:
            emit(type="memory_phase", status="skipped", session_id=session.id, reason=skip)
        else:
            phase_start = time.perf_counter()
            emit(type="memory_phase", status="start", session_id=session.id, writable=writable)
            log("\n\nRecording memory (deferred)...\n")
            writable_ids = {scope: r["memory_store_id"] for scope, r in scoped if r["access"] == "read_write"}
            before: dict[str, dict[str, str]] | None = None
            try:
                before = {scope: fetch_store(client, sid) for scope, sid in writable_ids.items()}
            except Exception as exc:
                log(f"  (memory snapshot unavailable: {exc})")
            try:
                summary, memory_stop = drive_turn(memory_phase_message(writable, tools, today), "memory")
                result.memory_summary = summary
                result.memory_stop_reason = memory_stop
                result.memory_status = "done" if memory_stop == "end_turn" else "error"
            except Exception as exc:
                result.memory_status = "error"
                result.memory_error = f"{type(exc).__name__}: {exc}"
                log(f"\n  [memory phase failed: {result.memory_error}]")
            if before is not None:
                try:
                    after = {scope: fetch_store(client, sid) for scope, sid in writable_ids.items()}
                    result.memory_changes = memory_diff(before, after)
                except Exception as exc:
                    log(f"  (memory diff unavailable: {exc})")
            result.timings["memory"] = round(time.perf_counter() - phase_start, 3)
    else:
        result.answer_phase_writes = len(memory_writes)

    result.usage = fetch_usage()
    if usage_log is None:
        usage_log = bool(os.environ.get("MEMORY_USAGE_LOG"))
    if usage_log:
        try:
            from curator.usage import log_hits
            log_hits(result, question=question, tenant=tenant_id, user=user_id,
                     db=usage_log if isinstance(usage_log, str) else None)
        except Exception as exc:
            log(f"  (usage log failed: {exc})")
    for bg in stats_threads:
        bg.join()
    if report_stores:
        def final_stats(item: tuple[str, dict[str, Any]]) -> tuple[str, dict[str, Any]]:
            scope, res = item
            return scope, store_stats(fetch_store(client, res["memory_store_id"]), scope)

        try:
            with ThreadPoolExecutor(max_workers=3) as pool:
                for scope, stats in pool.map(final_stats, scoped):
                    result.store_stats[scope] = stats
                    emit(type="store_stats", scope=scope, stats=stats)
        except Exception as exc:
            if not deferred:
                raise
            log(f"  (store stats unavailable: {exc})")
        if verbose:
            print_store_report(result.store_stats)
            if result.usage:
                print(f"Usage: {format_usage(result.usage)}")
    mark("total")
    result.timings.update(marks)
    phase_writes = len(memory_writes) - result.answer_phase_writes
    if deferred and result.memory_status != "skipped":
        emit(type="memory_phase", status="error" if result.memory_status == "error" else "done",
             session_id=session.id, writes=phase_writes, elapsed=result.timings.get("memory"),
             summary=result.memory_summary, error=result.memory_error or result.memory_stop_reason
             if result.memory_status == "error" else None, changes=result.memory_changes,
             store_stats=result.store_stats, usage=result.usage)
    emit(type="final", timings=result.timings, session_id=session.id, stop_reason=stop_reason, usage=result.usage,
         errors=session_errors, memory_writes=len(memory_writes), memory_mode=memory_mode,
         memory_status=result.memory_status)
    return result


def memory_diff(before: dict[str, dict[str, str]], after: dict[str, dict[str, str]]) -> dict[str, Any]:
    """What a memory phase changed, per scope: files touched and fact ids added or updated."""
    import memory_facts as mf

    def facts(files: dict[str, str]) -> dict[str, tuple]:
        parsed, _ = mf.parse_store(files)
        return {f.id: (f.status, f.claim, f.valid_until, f.superseded_by, f.conflict_with, f.note) for f in parsed}

    out: dict[str, Any] = {"files_changed": 0, "facts_added": 0, "facts_updated": 0, "scopes": {}}
    for scope in sorted(set(before) | set(after)):
        b, a = before.get(scope, {}), after.get(scope, {})
        files = sorted(p for p in set(b) | set(a) if b.get(p) != a.get(p))
        fb, fa = facts(b), facts(a)
        added = sorted(set(fa) - set(fb))
        updated = sorted(i for i in set(fa) & set(fb) if fa[i] != fb[i])
        out["scopes"][scope] = {"files": files, "added": added, "updated": updated}
        out["files_changed"] += len(files)
        out["facts_added"] += len(added)
        out["facts_updated"] += len(updated)
    return out


class SessionRun:
    """Non-blocking run_session: `answer_ready` is set once turn 1 idles (deferred) or the run ends (inline)."""

    def __init__(self, client: Anthropic, **kwargs: Any):
        self.answer_ready = threading.Event()
        self.done = threading.Event()
        self.answer: SessionResult | None = None
        self.result: SessionResult | None = None
        self.error: BaseException | None = None
        user_on_answer = kwargs.pop("on_answer", None)

        def on_answer(res: SessionResult) -> None:
            self.answer = res
            self.answer_ready.set()
            if user_on_answer is not None:
                user_on_answer(res)

        def work() -> None:
            try:
                self.result = run_session(client, on_answer=on_answer, **kwargs)
                if self.answer is None:
                    self.answer = self.result
            except BaseException as exc:
                self.error = exc
            finally:
                self.answer_ready.set()
                self.done.set()

        self.thread = threading.Thread(target=work, daemon=True, name="session-run")
        self.thread.start()

    def wait_answer(self, timeout: float | None = None) -> SessionResult | None:
        self.answer_ready.wait(timeout)
        if self.error is not None and self.answer is None:
            raise self.error
        return self.answer

    def wait(self, timeout: float | None = None) -> SessionResult | None:
        self.done.wait(timeout)
        if self.error is not None:
            raise self.error
        return self.result


def start_session(client: Anthropic, **kwargs: Any) -> SessionRun:
    return SessionRun(client, **kwargs)


def _emit_live_stats(client: Anthropic, scoped: list[tuple[str, dict[str, Any]]], mounts: dict[str, str],
                     inp: dict[str, Any], emit: Callable[..., None]) -> None:
    text = json.dumps(inp, default=str)
    for scope, res in scoped:
        mount = mounts.get(scope)
        if mount and mount in text and res.get("access") != "read_only":
            try:
                stats = store_stats(fetch_store(client, res["memory_store_id"]), scope)
            except Exception:
                continue
            emit(type="store_stats", scope=scope, stats=stats, live=True)


def teardown(client: Anthropic, provisioned: dict[str, Any], *, verbose: bool = True) -> None:
    """Delete stores and archive agent + environment created by provision(). Never call on the
    resources in .agent_id/.environment_id/.stores.json."""
    protected = {Path(f).read_text().strip() for f in (".agent_id", ".environment_id", ".memory_store_id")
                 if Path(f).exists()}
    if STORES_FILE.exists():
        local = load_stores()
        protected |= {local["org"], *local["tenants"].values(), *local["users"].values()}
    stores = provisioned.get("stores", {})
    store_ids = [stores.get("org")] + list(stores.get("tenants", {}).values()) + list(stores.get("users", {}).values())
    steps = [(f"memory store {sid}", lambda sid=sid: client.beta.memory_stores.delete(sid)) for sid in store_ids if sid]
    if provisioned.get("agent_id"):
        steps.append((f"agent {provisioned['agent_id']}", lambda: client.beta.agents.archive(provisioned["agent_id"])))
    if provisioned.get("environment_id"):
        steps.append((f"environment {provisioned['environment_id']}",
                      lambda: client.beta.environments.archive(provisioned["environment_id"])))
    touched = {provisioned.get("agent_id"), provisioned.get("environment_id"), *store_ids}
    if touched & protected:
        raise RuntimeError("Refusing to tear down resources referenced by local dot-files.")
    for label, action in steps:
        try:
            action()
            if verbose:
                print(f"  removed {label}")
        except Exception as exc:
            print(f"  could not remove {label}: {exc}")


def fetch_store(client: Anthropic, store_id: str) -> dict[str, str]:
    files: dict[str, str] = {}
    for item in client.beta.memory_stores.memories.list(store_id, path_prefix="/", view="full", limit=20):
        if getattr(item, "type", "memory") != "memory":
            continue
        content = getattr(item, "content", None)
        if content is None:
            content = client.beta.memory_stores.memories.retrieve(item.id, memory_store_id=store_id).content
        files[item.path] = content or ""
    return dict(sorted(files.items()))


def store_stats(files: dict[str, str], scope: str | None = None) -> dict[str, Any]:
    sizes = {path: len(content) for path, content in files.items()}
    largest = max(sizes.items(), key=lambda kv: kv[1]) if sizes else None
    stats: dict[str, Any] = {
        "files": len(sizes),
        "chars": sum(sizes.values()),
        "largest": largest,
        "has_index": any(p.rsplit("/", 1)[-1] == "INDEX.md" for p in sizes),
    }
    if scope in BUDGETS:
        b = BUDGETS[scope]
        stats["over_budget"] = (
            stats["files"] > b["max_files"] or stats["chars"] > b["max_chars"]
            or bool(largest and largest[1] > b["max_file_chars"])
        )
    return stats


def print_store_report(all_stats: dict[str, dict[str, Any]]) -> None:
    print("\nMemory store size:")
    for scope, stats in all_stats.items():
        b = BUDGETS.get(scope.split(":")[0])
        limit = f" / {b['max_files']} files, {b['max_chars']} chars" if b else ""
        largest = f", largest {stats['largest'][0]} ({stats['largest'][1]})" if stats["largest"] else ""
        flags = "" if stats["has_index"] else "  [no INDEX.md]"
        over = stats.get("over_budget")
        if over is None:
            over = bool(b and (stats["files"] > b["max_files"] or stats["chars"] > b["max_chars"]))
        if over:
            flags += "  [OVER BUDGET]"
        print(f"  {scope:14} {stats['files']} files, {stats['chars']} chars{limit}{largest}{flags}")


def format_usage(usage: dict[str, Any]) -> str:
    parts = [f"in={usage.get('input_tokens', '?')}", f"out={usage.get('output_tokens', '?')}",
             f"cache_read={usage.get('cache_read_input_tokens', '?')}"]
    cost = usage.get("list_cost")
    if cost:
        parts.append(f"list_cost=${float(cost['amount']) / 100:.2f} {cost.get('currency', '')}".rstrip())
    if usage.get("active_seconds") is not None:
        parts.append(f"active={usage['active_seconds']:.0f}s")
    return " ".join(parts)


def write_output(path: Path, header: str, question: str, result: SessionResult) -> None:
    path.parent.mkdir(exist_ok=True)
    path.write_text(f"=== {header} ===\nQuestion: {question}\n\n--- ANSWER ---\n{result.answer}\n")


def run_cli(*, header: str, title: str, docs_dir: Path, output: Path, question: str,
            extra_instructions: str | None = None, description: str | None = None) -> SessionResult:
    import argparse
    import os

    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--tenant", help="tenant id: mounts that tenant's store (and no other)")
    parser.add_argument("--user", help="user id: mounts that user's store")
    parser.add_argument("--today", type=date.fromisoformat, default=None,
                        help="override today's date (YYYY-MM-DD) injected into the first message")
    parser.add_argument("--max-cost-cents", type=int, default=DEFAULT_MAX_COST_CENTS,
                        help="session spend cap in US cents of list cost (0 = uncapped)")
    parser.add_argument("--question", default=question)
    args = parser.parse_args()

    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise SystemExit("Set ANTHROPIC_API_KEY before running.")
    for required in (".agent_id", ".environment_id"):
        if not Path(required).exists():
            raise SystemExit(f"Missing {required}. Run create_agent.py first.")

    client = Anthropic()
    result = run_session(
        client,
        agent_id=Path(".agent_id").read_text().strip(),
        environment_id=Path(".environment_id").read_text().strip(),
        stores=load_stores(),
        question=args.question,
        title=title,
        docs_dir=docs_dir,
        today=args.today,
        tenant_id=args.tenant,
        user_id=args.user,
        extra_instructions=extra_instructions,
        budget=budget_param(args.max_cost_cents),
    )
    write_output(output, header, args.question, result)
    print(f"\nSaved to {output}")
    if result.stop_reason == "budget_reached":
        print(f"WARNING: session stopped at the ${args.max_cost_cents / 100:.2f} budget cap; answer may be incomplete.")
    return result
