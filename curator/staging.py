from __future__ import annotations

import hashlib
import json
import re
import uuid
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Protocol

from memory_facts import Fact, parse_file, render_fact

PHASES = ("light", "rem", "deep")
OPS = ("add", "supersede", "retract", "merge", "summary", "promote", "prune")
STATUSES = ("staged", "accepted", "rejected", "applied")
WRITE_OPS = ("add", "supersede", "retract", "merge", "promote")
PROPOSALS_DIR = "/proposals"
MANIFEST_DIR = Path(__file__).resolve().parent.parent / "snapshots" / "curator-runs"
PYTHON_ONLY_FLAGS = ("exact-duplicate", "same-claim", "needs-review", "append-only-fallback")
RUNS_DIR = "/runs"

_META_FENCE = "proposal"
_LIST_KEYS = ("replaces", "flags")
_FLOAT_KEYS = ("score",)
_JSON_KEYS = ("evidence",)
_BLOCK_RE = re.compile(r"^```(\w[\w-]*)[^\n]*\n(.*?)^```[ \t]*$", re.S | re.M)


def new_run_id(now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    return now.strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6]


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9._-]+", "-", value.lower()).strip("-") or "x"


@dataclass
class Proposal:
    op: str
    id: str = ""
    run_id: str = ""
    phase: str = "deep"
    scope: str = "org"
    target_store_id: str = ""
    fact_blocks: list[str] = field(default_factory=list)
    replaces: list[str] = field(default_factory=list)
    rationale: str = ""
    origin: str | None = None
    trust: str | None = None
    evidence: dict[str, Any] = field(default_factory=dict)
    score: float | None = None
    flags: list[str] = field(default_factory=list)
    status: str = "staged"
    reason: str = ""
    target_path: str | None = None
    body: str = ""
    fact_id: str | None = None
    subject: str | None = None
    _facts: list[Fact] | None = field(default=None, init=False, repr=False, compare=False)
    _source_sha: str | None = field(default=None, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self.op not in OPS:
            raise ValueError(f"unknown op {self.op!r}")
        if self.fact_id and self.fact_id not in self.replaces:
            self.replaces = [self.fact_id, *self.replaces]
        if not self.rationale and self.reason and self.status == "staged":
            self.rationale = self.reason
        if not self.id:
            self.id = self.default_id()

    def default_id(self) -> str:
        key = self.subject or (self.replaces[0] if self.replaces else None)
        if not key and self.fact_blocks:
            facts = self.facts
            key = facts[0].id if facts else None
        digest = hashlib.sha1("\n".join([self.op, *self.replaces, *self.fact_blocks, self.body]).encode()).hexdigest()[:8]
        return f"{self.phase}-{self.op}-{_slug(key or 'misc')[:60]}-{digest}"

    @property
    def facts(self) -> list[Fact]:
        if self._facts is None:
            parsed: list[Fact] = []
            for i, block in enumerate(self.fact_blocks):
                got, _ = parse_file(f"/proposal/{self.id or 'new'}#{i}", block)
                parsed.extend(got)
            self._facts = parsed
        return self._facts

    @property
    def fact(self) -> Fact | None:
        facts = self.facts
        return facts[0] if facts else None

    def parse_errors(self) -> list[str]:
        out: list[str] = []
        for i, block in enumerate(self.fact_blocks):
            got, errs = parse_file(f"#{i}", block)
            out += [f"block {i} line {e.line}: {e.message}" for e in errs]
            if not got and not errs:
                out.append(f"block {i}: no ```fact block found")
        return out

    def sync_blocks(self) -> None:
        if self._facts is not None:
            self.fact_blocks = [render_fact(f) for f in self._facts]

    @property
    def path(self) -> str:
        return f"{PROPOSALS_DIR}/{self.run_id}/{self.id}.md"

    def to_markdown(self) -> str:
        self.sync_blocks()
        meta = []
        for f in fields(self):
            if f.name.startswith("_") or f.name in ("fact_blocks", "body", "fact_id"):
                continue
            value = getattr(self, f.name)
            if f.name in _LIST_KEYS:
                value = ", ".join(value)
            elif f.name in _JSON_KEYS:
                value = json.dumps(value, sort_keys=True) if value else ""
            elif value is None:
                value = ""
            meta.append(f"{f.name}: {str(value).replace(chr(10), ' ')}")
        parts = [f"# Proposal {self.id} ({self.op}, {self.status})", "", f"```{_META_FENCE}", *meta, "```", ""]
        if self.fact_blocks:
            parts += ["## Facts", ""]
            for block in self.fact_blocks:
                parts += [block.strip(), ""]
        if self.body:
            parts += ["## Body", "", "~~~markdown", self.body.rstrip(), "~~~", ""]
        return "\n".join(parts)

    @classmethod
    def from_markdown(cls, text: str, **defaults: Any) -> "Proposal":
        meta: dict[str, Any] = dict(defaults)
        blocks: list[str] = []
        for m in _BLOCK_RE.finditer(text):
            info, inner = m.group(1), m.group(2)
            if info == _META_FENCE:
                for line in inner.splitlines():
                    if ":" not in line:
                        continue
                    k, v = line.split(":", 1)
                    meta[k.strip()] = v.strip()
            elif info == "fact":
                blocks.append(f"```fact\n{inner.rstrip()}\n```")
        if not any(m.group(1) == _META_FENCE for m in _BLOCK_RE.finditer(text)):
            head = text.split("```", 1)[0]
            for line in head.splitlines():
                km = re.match(r"^([a-z_]+):\s?(.*)$", line.strip())
                if km:
                    meta[km.group(1)] = km.group(2).strip()
        body_m = re.search(r"^~~~markdown\n(.*?)^~~~[ \t]*$", text, re.S | re.M)
        known = {f.name for f in fields(cls) if not f.name.startswith("_")}
        kwargs: dict[str, Any] = {}
        for k, v in meta.items():
            if k not in known:
                continue
            if k in _LIST_KEYS:
                v = [x.strip() for x in v.split(",") if x.strip()] if isinstance(v, str) else list(v)
            elif k in _FLOAT_KEYS:
                v = float(v) if v not in ("", None, "none") else None
            elif k in _JSON_KEYS:
                if isinstance(v, str):
                    try:
                        v = json.loads(v) if v else {}
                    except json.JSONDecodeError:
                        v = {"text": v}
            elif k in ("origin", "trust", "target_path", "fact_id", "subject") and v in ("", "none"):
                v = None
            kwargs[k] = v
        kwargs["fact_blocks"] = blocks
        kwargs["body"] = body_m.group(1).rstrip() if body_m else ""
        return cls(**kwargs)

    def to_dict(self) -> dict[str, Any]:
        self.sync_blocks()
        return {k: v for k, v in asdict(self).items() if not k.startswith("_")}


@dataclass
class ApplyReport:
    run_id: str
    scope: str
    target_store_id: str
    dry_run: bool = False
    snapshot: str | None = None
    applied: list[str] = field(default_factory=list)
    rejected: dict[str, str] = field(default_factory=dict)
    skipped: dict[str, str] = field(default_factory=dict)
    fallback: list[str] = field(default_factory=list)
    writes: list[dict[str, Any]] = field(default_factory=list)
    verdicts: dict[str, dict[str, Any]] = field(default_factory=dict)
    errors_before: int | None = None
    errors_after: int | None = None
    facts_before: int | None = None
    facts_after: int | None = None

    def to_markdown(self) -> str:
        lines = [
            f"# Deep pass apply report {self.run_id}",
            "",
            f"- scope: {self.scope}",
            f"- target store: {self.target_store_id}",
            f"- dry run: {self.dry_run}",
            f"- snapshot: {self.snapshot or '-'}",
            f"- facts: {self.facts_before} -> {self.facts_after}",
            f"- validate() errors: {self.errors_before} -> {self.errors_after}",
            "",
            f"## Applied ({len(self.applied)})",
            *[f"- {pid}" for pid in self.applied],
            "",
            f"## Applied via append-only fallback ({len(self.fallback)})",
            *[f"- {pid}" for pid in self.fallback],
            "",
            f"## Rejected ({len(self.rejected)})",
            *[f"- {pid}: {why}" for pid, why in self.rejected.items()],
            "",
            f"## Skipped ({len(self.skipped)})",
            *[f"- {pid}: {why}" for pid, why in self.skipped.items()],
            "",
            f"## Guard verdicts ({len(self.verdicts)})",
            *[f"- {pid}: {v['outcome']} (guard {'ok' if v['guard_ok'] else 'FAIL'}, loss {v['loss_ratio']:.0%}"
              + (f", fallback {'ok' if v['fallback_ok'] else 'FAIL'}" if v['fallback_used'] else "")
              + (f"; {'; '.join(v['violations'])}" if v['violations'] else "") + ")"
              for pid, v in self.verdicts.items()],
            "",
            f"## Writes ({len(self.writes)})",
            *[f"- {w['action']} {w['path']} ({w.get('chars_before', 0)} -> {w.get('chars_after', 0)} chars)"
              for w in self.writes],
            "",
        ]
        return "\n".join(lines)


class StoreIO(Protocol):
    def read_all(self, prefix: str = "/") -> dict[str, str]: ...
    def write(self, path: str, content: str) -> None: ...


class MemoryStoreIO:
    """Thin wrapper over client.beta.memory_stores.memories for one store."""

    def __init__(self, client: Any, store_id: str):
        self.client = client
        self.store_id = store_id
        self._ids: dict[str, str] = {}
        self._sha: dict[str, str] = {}

    def _items(self, prefix: str) -> Iterable[Any]:
        mem = self.client.beta.memory_stores.memories
        for item in mem.list(self.store_id, path_prefix=prefix, view="full", limit=20):
            if getattr(item, "type", "memory") == "memory":
                yield item

    def read_all(self, prefix: str = "/") -> dict[str, str]:
        mem = self.client.beta.memory_stores.memories
        out: dict[str, str] = {}
        for item in self._items(prefix):
            content = getattr(item, "content", None)
            if content is None:
                content = mem.retrieve(item.id, memory_store_id=self.store_id).content
            content = content or ""
            out[item.path] = content
            self._ids[item.path] = item.id
            self._sha[item.path] = hashlib.sha256(content.encode()).hexdigest()
        return dict(sorted(out.items()))

    def write(self, path: str, content: str, *, expected: str | None = None) -> str:
        mem = self.client.beta.memory_stores.memories
        if path not in self._ids:
            self.read_all(prefix=path.rsplit("/", 1)[0] + "/")
        if path in self._ids:
            kwargs: dict[str, Any] = {"memory_store_id": self.store_id, "content": content}
            if expected is not None:
                kwargs["precondition"] = {"type": "content_sha256",
                                          "content_sha256": hashlib.sha256(expected.encode()).hexdigest()}
            mem.update(self._ids[path], **kwargs)
            action = "update"
        else:
            created = mem.create(self.store_id, path=path, content=content)
            self._ids[path] = created.id
            action = "create"
        self._sha[path] = hashlib.sha256(content.encode()).hexdigest()
        return action


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _manifest_path(run_id: str) -> Path:
    return MANIFEST_DIR / f"{_slug(run_id)}.json"


def load_manifest(run_id: str) -> set[str]:
    try:
        return set(json.loads(_manifest_path(run_id).read_text()))
    except (FileNotFoundError, json.JSONDecodeError):
        return set()


def _record(run_id: str, shas: Iterable[str]) -> None:
    path = _manifest_path(run_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(sorted(load_manifest(run_id) | set(shas)), indent=1))


def save_proposals(io: StoreIO, proposals: Iterable[Proposal]) -> list[str]:
    """Python-side writes. Each saved file's sha goes into a LOCAL manifest the LLM sessions cannot reach."""
    paths, by_run = [], {}
    for p in proposals:
        text = p.to_markdown()
        io.write(p.path, text)
        p._source_sha = _sha(text)
        by_run.setdefault(p.run_id, []).append(p._source_sha)
        paths.append(p.path)
    for run_id, shas in by_run.items():
        _record(run_id, shas)
    return paths


def is_python_authored(p: Proposal) -> bool:
    return p._source_sha is not None and p._source_sha in load_manifest(p.run_id)


def sanitize_untrusted(p: Proposal, phase: str | None = None) -> Proposal:
    """Strip every trust-bearing field an LLM could have written into a staging file."""
    p.origin, p.trust = "session", None
    p.flags = [f for f in p.flags if f not in PYTHON_ONLY_FLAGS]
    for f in p.facts:
        f.origin, f.trust = None, None
    p.sync_blocks()
    if p.status != "rejected":
        p.status = "staged"
    if phase and not p.id.startswith(f"{phase}-") and p.status != "rejected":
        p.status, p.reason = "rejected", f"LLM-authored file name must start with '{phase}-'"
    if p.id.startswith("deep-") and p.status != "rejected":
        p.status, p.reason = "rejected", "only Python writes deep- proposals"
    return p


def load_proposals(io: StoreIO, run_id: str, **defaults: Any) -> list[Proposal]:
    out: list[Proposal] = []
    for path, text in io.read_all(prefix=f"{PROPOSALS_DIR}/{run_id}/").items():
        if not path.endswith(".md"):
            continue
        try:
            p = Proposal.from_markdown(text, **{"run_id": run_id, **defaults})
        except (TypeError, ValueError) as exc:
            p = Proposal(op="add", run_id=run_id, status="rejected", reason=f"unreadable proposal file: {exc}",
                         evidence={"file": path}, body=text.replace("```", "` ` `").replace("~~~", "~ ~ ~")[:4000], **{k: v for k, v in defaults.items() if k in ("phase", "scope", "target_store_id")})
        p.run_id = run_id
        p._source_sha = _sha(text)
        stem = path.rsplit("/", 1)[-1][:-3]
        if p.id != stem:
            p.evidence.setdefault("declared_id", p.id)
            p.id = stem
        out.append(p)
    return sorted(out, key=lambda p: (PHASES.index(p.phase) if p.phase in PHASES else 9, p.id))


def save_report(io: StoreIO, report: ApplyReport) -> str:
    path = f"{RUNS_DIR}/{report.run_id}/apply-report.md"
    io.write(path, report.to_markdown())
    return path


def staging_store_name(prefix: str, scope: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", f"{prefix}-staging-{scope}".lower()).strip("-")
