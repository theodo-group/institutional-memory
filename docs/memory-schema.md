# Memory schema `im-facts/1`

The agent writes memory with plain file tools. `memory_facts.py` parses it strictly. `prompts.py` teaches the format to the agent, and `SYSTEM_PROMPT` contains the same rules as this page.

## Why

After session 1, memory was free-form markdown. `/people-and-teams.md` had no "as of" date and no source, so session 2 could not tell which version of a contradicted fact was older. The agent also did not know today's date. This schema fixes both:

- Every fact carries **provenance**: source document, authority, and when it was observed.
- Every fact carries **two time axes**. The world-time window is `effective_from` to `valid_until`. The record time is `observed_at`.
- Contradictions are handled by **supersession, not overwrite**. Old facts stay with `status: superseded`, so the agent can say "was a pairing session until 2026-05-15, now the Foundations course".
- The first user message gives `Today's date: YYYY-MM-DD`. Validity is judged against that date.

## Store layout

Each scope has its own store, mounted at `/mnt/memory/<store-name>/`: `<prefix>-org`, `<prefix>-tenant-<tid>` and `<prefix>-user-<uid>`. The first user message says which mount is which. The org store may be read-only in Q&A-only sessions. Session documents are read-only files under `/mnt/session/uploads/docs/`. Budgets: org 20 files / 40k chars, tenant 10 / 20k, user 5 / 8k, and at most 8k chars per file (4k in the user store). Over budget, the agent still writes the fact and adds `MEMORY BUDGET EXCEEDED: <scope>` to its answer, because blocks are never deleted. `session-log.md` goes in the most specific writable store mounted (user, else tenant, else org); a tenant or user session never logs to the shared org store.

All files sit flat at the store root. For example, `/mnt/memory/institutional-memory/prod-access.md` in the container appears as `/prod-access.md` in the store.

| File | Content | Parsed |
| --- | --- | --- |
| `INDEX.md` | `schema: im-facts/1`, then `\| file \| topics \| subjects \| updated \|` with one row per topic file | by the retrieval layer |
| `<topic>.md` | Fact blocks, with headings and one-line notes between them. Examples: `prod-access.md`, `people.md`, `services.md` | yes |
| `session-log.md` | One line per session: `- YYYY-MM-DD \| Q: ... \| A: ... \| changed: <ids>` | no |

## Fact block

A fact is a fenced code block with the info string `fact`. It holds one `key: value` per line. A line indented under a key continues that key's value.

```fact
id: pol.prod-access.readonly.trigger@2026-01-01
subject: pol.prod-access.readonly.trigger
claim: Read-only prod access requires 2 weeks of tenure and a completed 30-minute SRE pairing session.
source: access-policy.md
authority: policy
effective_from: 2026-01-01
valid_until: 2026-05-15
observed_at: 2026-12-09
confidence: high
status: superseded
superseded_by: pol.prod-access.readonly.trigger@2026-05-15
scope: org
note: Doc says "Effective January 2026"; onboarding handbook agrees.
```

| Key | Required | Values |
| --- | --- | --- |
| `id` | parse | `<subject>@<effective_from>`. Unique within a scope |
| `subject` | parse | Stable lowercase dotted slot key that holds **one** current value per scope. Prefixes: `pol.`, `proc.`, `people.`, `svc.`, `cust.`, `gap.` |
| `claim` | parse | One self-contained sentence |
| `status` | parse | `active` \| `superseded` \| `retracted` |
| `source` | provenance | Doc file name (`#section` optional), `user@YYYY-MM-DD`, or `inference` |
| `authority` | provenance | `policy` > `directory` > `handbook` > `user` > `inferred` |
| `effective_from` | provenance | `YYYY-MM-DD`, the date the fact became true in the world. A month-only date becomes the 1st, with a `note` |
| `observed_at` | provenance | `YYYY-MM-DD`, the session date when the fact was recorded |
| `valid_until` | optional | `YYYY-MM-DD`, **exclusive**, or `open`. "through 2026-06-30" is written `2026-07-01` |
| `confidence` | optional | `high` \| `medium` \| `low` |
| `superseded_by` | optional | Id of the successor, or `none` |
| `conflict_with` | optional | Comma-separated ids of same-authority facts this one unresolvably disagrees with |
| `scope` | optional | `org` (default), or `<kind>:<name>` such as `tenant:acme` or `team:sre` |
| `note` | optional | Free text |
| `origin` | optional (agent writes it) | `doc` \| `user` \| `session` \| `system`, meaning how the claim entered memory. Missing means unknown, which is treated as unverified for promotion |
| `trust` | optional (curator only) | `verified` \| `unverified` \| `untrusted`. The curator computes it from origin, authority and a check against the source, and only the deep pass writes it. The agent never writes it. `confidence` is separate and unchanged |
| `entity` | optional | `kind:slug` the fact is about, e.g. `person:yuki-tanaka`, `service:payment-service`. Used by the SQLite projection |
| `predicate` | optional | Lowercase relation word, e.g. `holds-role`, `owns`, `on-leave` |
| `object_ref` | optional | `kind:slug` target, e.g. `role:head-of-engineering`, `team:sre` |

`none`, `null`, `open`, `-`, `n/a` and an empty value all mean "no value".

A fact is **true on day d** when `effective_from <= d < valid_until` and its status is not `retracted`.

## Supersession rules

1. **Authority ranking.** A newer fact replaces an older one only when its authority is **the same or higher** and its `effective_from` is later. A lower-authority source that disagrees never replaces a higher one. For example, the handbook's "IAM tool" does not replace the access policy's "Okta". The disagreement goes in the authoritative fact's `note`.
2. **Supersede.** Edit the old block: set `status: superseded`, `valid_until: <new effective_from>` and `superseded_by: <new id>`. Then add the new block with the same subject. Never delete a block.
3. **Dropped, not replaced.** Sometimes a superseding document is silent on something the old one said. For example, the 2026-05-15 policy does not mention the 24h urgent exception. In that case, supersede the old fact with a fact on the same subject whose claim starts with `UNCLEAR:`, with `confidence: low`.
4. **Expiry.** An `active` fact with `valid_until <= today` has expired, for example "on leave through July 2026" read on 2026-12-09. Supersede it with the current state.
5. **Same-authority conflict.** Two sources of the same authority disagree, and nothing (no effective date, no explicit "supersedes") says which is newer. Keep both facts active, give each a `conflict_with: <other id>` (the legacy `note: CONFLICT with <id>` is still accepted), and give the more conservative reading in the answer.
6. **Retraction.** A fact found to be wrong gets `status: retracted` and a reason in `note`.

## Validator (`memory_facts.validate(facts, today)`)

| Kind | Severity | Meaning |
| --- | --- | --- |
| `missing_provenance` | error | One of source, authority, effective_from or observed_at is missing |
| `duplicate_id` | error | The same id appears twice in one scope |
| `dangling_superseded_by` | error | `superseded_by` points at no fact, or at the fact itself |
| `supersession_cycle` | error | A `superseded_by` chain loops back on itself, so the subject has no current value |
| `missing_superseded_by` | error | `status: superseded` with no successor |
| `inconsistent_status` | error/warning | An active fact names a successor, a superseded fact has no `valid_until`, or the window is empty |
| `conflicting_active` | error | Two active facts share a subject and scope, and their windows overlap. This is what overwrite-by-append looks like |
| `flagged_conflict` | warning | Like `conflicting_active`, but at least one of the two names the other in `conflict_with` (or the legacy `note: CONFLICT with <id>`). This is a known same-authority disagreement that the agent kept on purpose (rule 6) |
| `dangling_conflict_with` | warning | `conflict_with` names an id that does not exist |
| `expired_active` | error | Still active, but `valid_until <= today` |
| `authority_inversion` | error | A fact was superseded by a lower-authority fact |
| `supersession_gap` | warning | The predecessor's `valid_until` differs from the successor's `effective_from` |

## Python API

```python
from memory_facts import parse_store, validate, active_facts, stale_facts, history, current, explain_history

facts, parse_errors = parse_store({"/prod-access.md": text, ...})
issues = validate(facts, date(2026, 12, 9))
active_facts(facts, today)       # status active and true today
stale_facts(facts, today)        # status active but NOT true today (expired or not yet effective)
current(facts, subject, as_of)   # the fact true on as_of (active preferred, then higher authority, then newest)
history(facts, subject)          # every version, oldest first, following superseded_by links
explain_history(facts, subject)  # "[superseded] 2026-01-01 -> 2026-05-15: ... (source: ..., policy)"
```

Parse errors (`ParseError(path, line, message)`) cover structural problems: unknown or duplicate keys, lines that are not `key: value`, bad enum values, malformed dates, unterminated blocks, and fact-like blocks fenced as `yaml` instead of `fact`. Missing provenance is not a parse error. The fact still parses, and `validate` reports it.

## Round 1 to round 2 worked example

| Subject | Round 1 fact (superseded) | Round 2 fact (active) |
| --- | --- | --- |
| `pol.prod-access.readonly.tenure` | 2 weeks, policy, 2026-01-01 to 2026-05-15 | 3 working days, policy, from 2026-05-15 |
| `pol.prod-access.readonly.trigger` | SRE pairing session | Prod Access Foundations course + assessment |
| `pol.prod-access.readonly.request-channel` | `#sre-access-requests` Slack ticket | IAM platform, JIT 4-hour windows |
| `pol.prod-access.urgent-exception` | On-call SRE 24h grant | `UNCLEAR:` not mentioned in the 2026-05-15 policy (confidence low) |
| `pol.prod-access.readonly.legacy-grandfathering` | n/a | Old access kept 2026-05-15 to 2026-07-01, then a successor fact: no longer valid |
| `people.role.head-of-engineering` | Anika Reddy, directory, to 2026-04-15 | Yuki Tanaka, directory, from 2026-04-15 |
| `people.diego-sanchez.availability` | On leave through July 2026 | Returned May 2026 (confidence medium, month-only date) |
