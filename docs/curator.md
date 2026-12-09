# Phased memory curator

The old curator (one Haiku agent with read/write access, "prune anything older than 90 days") could silently delete memory. The new curator splits the work into three phases. **Only the last phase can change memory, and that phase is Python, not an LLM.** A bad merge or a hallucinated retraction ends up as a rejected or staged proposal, never as lost memory.

```bash
python -m curator.run --prefix im --scope org --sessions sesn_... [--dry-run] [--approve auto|manual] [--no-llm] [--today 2026-12-09]
python -m curator.run --prefix im --scope tenant:acme --run-id <id> --deep-only --accept <proposal ids>   # human-approved re-apply
python stretch_memory_curator.py --scope org --sessions sesn_...                     # same, targets the .stores.json stores
```

## Phases

```mermaid
flowchart LR
    T[(target store<br/>org / tenant / user)]
    S[(staging store<br/>&lt;prefix&gt;-staging-&lt;scope&gt;)]
    X[session transcripts<br/>sessions.events.list]
    subgraph LIGHT [LIGHT - claude-haiku-4-5]
        D[deterministic dedupe<br/>memory_facts] --> P1[merge proposals]
        L[LLM session<br/>target read_only<br/>staging read_write] --> P2[add / supersede / retract proposals]
    end
    subgraph REM [REM - claude-sonnet-5-5]
        G[entity groups<br/>entity / predicate / object_ref] --> R[LLM session<br/>target read_only] --> P3[summary proposals]
    end
    subgraph DEEP [DEEP - Python only]
        U[usage.usage_proposals<br/>prune / promote] --> Q
        Q[review gate<br/>provenance.adjudicate<br/>apply_proposal] --> GU{safety.guard}
        GU -- ok --> A[accepted]
        GU -- violations --> F{append_only_fallback<br/>passes guard?}
        F -- yes --> A
        F -- no --> RJ[rejected, kept in staging]
        A --> SN[safety.snapshot] --> W[memories.update<br/>content_sha256 precondition]
    end
    T -. read .-> D & L & R & Q
    X --> L
    P1 & P2 & P3 --> S
    S --> Q
    W --> T
    DEEP --> REP[/runs/&lt;run_id&gt;/apply-report.md/]
    REP --> S
```

| Phase | Who | Reads | Writes | Output |
| --- | --- | --- | --- | --- |
| light | Python dedupe + Haiku session | target (read_only), transcripts | staging `/proposals/<run_id>/light-*.md` | `merge` (exact copies, same-claim twins), `add`, `supersede`, `retract` |
| rem | Sonnet session (deterministic fallback with `--no-llm`) | target (read_only), light proposals | staging `/proposals/<run_id>/rem-*.md` | one `summary` per entity, fixes for validator errors |
| deep | Python | target, staging, usage DB | target store (only here), staging statuses, apply report | `ApplyReport` |

Models are set with `--light-model` / `--rem-model` or `CURATOR_LIGHT_MODEL` / `CURATOR_REM_MODEL`.

## Proposals

`curator/staging.py` defines `Proposal` and stores one markdown file per proposal in the staging store, at `/proposals/<run_id>/<id>.md`. The file has a `proposal` metadata block (`op`, `phase`, `replaces`, `rationale`, `evidence`, `origin`, `trust`, `score`, `flags`, `status`, `reason`, `target_path`) followed by the new im-facts/1 `fact` blocks, or by a `~~~markdown` body for summaries. The file name stem is the proposal id. When proposals are loaded, Python sets the phase, run, scope and target, and it forces LLM-written proposals back to `staged`, so an LLM cannot accept its own proposals. Proposals that do not parse are `rejected` with the parse errors as the reason.

| op | Deep-pass effect |
| --- | --- |
| add / promote | Append new fact blocks to `target_path` or the file that already holds the subject. Refused if the id already exists or the scope does not match |
| supersede | Old block gets `status: superseded`, `valid_until`, `superseded_by`. The new block is appended next to it. Refused if the new fact has lower authority or is not newer |
| retract | `status: retracted` plus a note. Never removed |
| merge | Byte-identical copies collapse to one. Same-claim twins: the weaker copy is retracted as `duplicate of <id>` |
| prune | The block moves to `/archive.md`, so history is kept |
| summary | Upserts a `## <entity>` section in `/themes.md`, which is derived and not a source. Fenced blocks are refused |

Status lifecycle: `staged` -> `accepted` (the gates pass) -> `applied` (written). Any gate failure makes it `rejected`. In `--approve manual`, only the ids passed with `--accept` are applied: `python -m curator.run ... --run-id <id> --deep-only --approve manual --accept <proposal ids>`.

## Safety guarantees

1. **LLM phases cannot write memory.** `curator.llm.curator_resources` mounts the target store `read_only` and the staging store `read_write`. It raises `StagingViolation` if the target would be writable, or if staging and target are the same store. After `sessions.create` it checks the mounts the API reports.
2. **One writer.** Only `curator.deep.write_changes` calls `memories.create/update`. No code path calls `memories.delete`. `apply_proposal` raises an error if a file would disappear.
3. **Every write passes `curator.safety.guard`.** Each accepted proposal is applied to an in-memory copy and checked with `guard(before, after, today)`. The guard rejects deleted facts, dropped sources, more `validate()` errors and more parse errors. When the guard rejects a proposal, `append_only_fallback` tries to keep only the additive and status-transition parts, and those must pass the guard too.
4. **Provenance gate.** `supersede` must pass `curator.provenance.adjudicate`: doc origin, trust above low, authority at least that of the old fact, and a newer date. An `add` that contradicts an active fact is refused and has to be proposed as a supersede.
5. **Human review for risky ops in auto mode.** Some proposals stay `staged` with the `needs-review` flag until a human passes their id with `--accept`: LLM-proposed `retract`, non-deterministic `merge`, advisory usage `promote`, and any `add` that `filter_promotable` flags (an untrusted origin such as `user@` or session inference).
6. **Recoverable.** Before writing, `curator.safety.snapshot` saves the whole store locally under `snapshots/<store_id>/`. `curator.safety.restore` rolls back to it. Writes use a `content_sha256` precondition, so a concurrent agent write makes the deep pass fail instead of overwriting it.
7. **No self-approval.** A `status: accepted` read from staging is never trusted. Every proposal file Python saves (dedupe merges, deterministic summaries, sanitised LLM proposals) has its sha256 recorded in a local manifest, `snapshots/curator-runs/<run_id>.json`, which the curator sessions cannot reach. Any file whose sha is not in the manifest is treated as LLM-authored: `origin` is forced to `session`, `trust` and fact-level origin and trust are cleared, the Python-only flags (`exact-duplicate`, `same-claim`, ...) are stripped, and the status goes back to `staged`. A `deep-` id, or an id without the session's own phase prefix, is rejected. This covers REM editing light proposals as well. Human approval goes on the command line (`--accept <id> ...`, with `--approve manual` to apply only those ids), never into staging. `--accept` lifts the needs-review gate only. It never lifts the provenance or guard checks.
8. **Auditable.** Each run leaves its proposals with their final status and reason, plus `/runs/<run_id>/apply-report.md` (applied, fallback, rejected, skipped, writes, fact count and validator errors before and after), in the staging store.

## Tests

`tests/test_curator_phases.py` runs offline with a fake memories client. It covers dedupe, the staging round-trip, that light and REM never write the target (with and without a simulated LLM), that the target cannot be mounted writable, that deep applies only accepted proposals and never loses a fact, dry-run, manual approval, guard rejection and summary upsert.
