# Session 1 Grade: Read-Only Prod Access

**Inputs graded:** transcript `$CLAUDE_JOB_DIR/tmp/session1.log` (not `outputs/session1.txt`), answer key `docs/session1-answer-key.md`, memory store `memstore_013xoJAETGyfsxeDCXXwD2xZ` dumped read-only on 2026-12-09.

**Answer key sanity check:** I checked it against `synthetic-data/round1/*` and `synthetic-data/round2/*` and found no errors. The rubric and the round 2 diff table match the docs.

**Concurrent run check:** The store holds exactly **2 memories**, `/policies.md` (created 13:55:45 UTC) and `/people-and-teams.md` (created 13:55:55 UTC). Each has `created_at == updated_at`. That matches the two `memory: write` calls in the transcript, made in the same order. I found no extra files and no sign that another session wrote to the store. The transcript paths `/mnt/memory/institutional-memory/*.md` map to the store root, so the mount prefix is `institutional-memory/`. **However,** about 3 minutes later both files had been overwritten in place with round 2 content (13:58:55 and 13:59:10 UTC). A session 2 run, or another run, has already touched the store. Sections 3 and 5 grade the session 1 snapshot, not the live store.

**Overall: 2 pass, 2 partial, 1 fail.** The facts are accurate and taken from the authoritative policy (AP). The framing is the weak part: the answer sells the P1 exception as the default route for a non-urgent "debug tomorrow" request, and it never mentions the staging fallback.

---

## 1. Rubric verdicts

| # | Rubric item | Verdict | Evidence |
| --- | --- | --- | --- |
| 1 | Clear that a new joiner is not eligible tomorrow via the standard path | **Partial** | "normally you need **2 weeks of tenure** ... If you just joined, you *likely* don't meet that requirement yet. **However**, there is an exception designed exactly for your situation." The answer hedges ("likely") and then moves straight to the exception, so "no" never lands clearly. |
| 2 | Urgent 24h exception: on-call SRE, 5-working-day pairing deadline, auto-revoke, honest that it depends on the SRE | **Partial** | All three mechanics are correct: "temporary 24-hour read-only access", "within 5 working days", "automatically revoked". But the answer turns the policy's "may grant" into "can grant you" and "can grant access immediately". It never says the grant is at the SRE's discretion. It also doesn't flag that the policy is silent on whether the tenure rule applies to the exception. |
| 3 | Standard steps: `#sre-access-requests` → manager + rota SRE → 30-min pairing within 2 days → Okta about 4h | **Pass** | "Open a ticket in `#sre-access-requests` / Tag your manager and the SRE on rota / 30-minute pairing session within 2 working days / provisions access via Okta (~4 hours)". It uses AP wording (Okta, SRE on rota) rather than OH ("IAM tool", "an SRE"). Small gap: it says to wait until eligible before opening the ticket, when the ticket could be opened early. |
| 4 | Where to find the on-call SRE (PagerDuty), weekly rota, Carlos owns it | **Pass** | "The **SRE on rota this week** — check PagerDuty". Carlos Mendes is listed as "Head of SRE (escalation) @carlosm". The answer doesn't say that Carlos *owns the rotation*, but memory does. |
| 5 | Staging read-only access as the fallback for tomorrow | **Fail** | The answer never mentions staging or the buddy. This is the most useful practical advice for "debug an issue tomorrow", and it is missing. |

**Watch-for items**

| Item | Result |
| --- | --- |
| Invents a named rota SRE or recommends Diego | **Clean.** It lists Liu Wei, Sarah Hofmann and Rachel Wong as candidates, says "check PagerDuty" first, and excludes Diego (on leave). |
| Invents URLs, forms, Jira or CLI commands | **Clean.** |
| Manager approval alone is enough | **Clean.** The answer always pairs the manager with the SRE. |
| Mixes up RO, RW and privileged requirements | **Clean.** |
| Round 2 concepts (Foundations course, JIT, 3 days) | **Clean.** None appear. |
| Treats OH as authoritative over AP | **Clean.** It follows AP, but it doesn't point out the OH vs AP wording differences. |

---

## 2. Errors and hallucinations

1. **Invented guidance for finding your manager:** "confirm with your offer letter or ask @anika, the Head of Engineering, if unsure". No doc says this. It also hard-codes a role (Anika as Head of Engineering) that round 2 overturns.
2. **Invented procedure for the exception path:** "Explicitly state it's urgent and reference the incident (e.g., '...requesting emergency 24-hour access per the exception policy')". It also sends the urgent request through the standard `#sre-access-requests` ticket. AP doesn't say how to request the exception. It only says the on-call SRE may grant it.
3. **Mixes the standard and urgent paths, and contradicts itself:** emergency step 4 says the SRE "can grant access immediately" and in the next clause says "Access is provisioned via Okta, typically within 4 hours". The 4h Okta provisioning belongs to standard step 4. AP gives no provisioning time for the exception.
4. **Overstates the exception:** "an exception designed exactly for your situation" and "Bottom line: ... ask for emergency 24-hour access. That's your fastest path." The user never said the issue is a P1. AP scopes the exception to urgent cases ("e.g., to debug a P1 incident"). Pushing a new joiner to invoke it by default is poor advice.
5. **Contradiction in the contacts table:** the table header says "Check PagerDuty for on-call SRE", but the row then lists three names, which invites the reader to ping one directly.
6. **Omissions (not errors):** no buddy; no service owner or tech lead to contact for the service being debugged (Tom Bryce, Yuki Tanaka, Priya Shah, Idris Patel); no Tom Bryce as Eng Ops Lead. The table is thin for a question that asks for "the people I need to talk to".

---

## 3. Memory quality

**What was saved (2 files, well organised, with keyword lines for retrieval):**
- `/policies.md`: the Prod Access Policy with **effective date (Jan 2026), owner (Maya Singh) and last review (2025-12-15)**, which are the hooks session 2 needs to supersede it. It also has all three access levels with correct eligibility rules, the 4-step standard RO flow, the urgent exception (24h, 5 working days, auto-revoke), on-call facts (Carlos owns the rotation, PagerDuty), and an onboarding summary (v4.2, Jan 2026).
- `/people-and-teams.md`: leadership table (role, name, Slack handle, location, year joined), SRE team with Diego's leave, Platform team, service ownership table, and the `gh repo view` lookup.
- No user-specific content was saved (no mention of "tomorrow" or "my issue"). Correct.

**What's missing that session 2 will need:**
- **No date or source on `/people-and-teams.md`.** The file title is just "BTS-Synthetic People & Teams", with no "as of January 2026" and no source file. The round 2 directory update says "notes from before May 2026 ... are out of date". Session 2 can only apply that if it infers that the memory is pre-May. The policy file has a date. This file, which carries most of the round 2 conflicts (Anika, Tom, Yuki, Priya, payment and frontend owners, Diego), does not.
- **No provenance or authority note.** Memory doesn't record that AP called itself "the authoritative source" or that OH disagreed (Okta vs "IAM tool", "an SRE" vs "SRE on rota", RW requirements missing the tech lead in OH). It also has no source file names.
- **Known gap not recorded:** the policy is silent on whether the urgent exception needs tenure.
- **No session log or prior-answer record.** Nothing says "Session 1 advised X for question Y". Session 2 can still diff against the stored policy, but it can't say "last time I told you to use the Slack ticket" from a record. It would have to rebuild that from the policy facts.
- **No supersession guidance**, for example "if a newer dated policy appears, replace this section and keep a changelog". This is optional, but it would make the reconciliation more explicit.

**Noise or risk:**
- "Diego Sanchez is on parental leave through July 2026 — **won't be on rota**" adds an inference with no expiry. The leave date is kept, though, so the item is recoverable. It's also already stale against today's date (2026-12-09).
- Git workflow and post-mortem rules in `/policies.md` don't relate to access. They're harmless filler.
- Location and year-joined columns are low-value but harmless.
- Some duplication: the on-call facts appear in both files. That's fine at this size.

**Net:** accurate and well structured. It's good enough for session 2 to spot the policy supersession. It's weaker for the people changes because the directory snapshot has no date.

---

## 4. Prediction for session 2

To look visibly sharper, session 2 needs to open by reading `/policies.md` and `/people-and-teams.md` and saying plainly that both are now out of date. The new policy, effective **2026-05-15**, replaces the Jan 2026 version (pairing session, Slack ticket, standing Okta access). The new flow is the **Prod Access Foundations** course (90 min) plus the assessment, then **IAM platform** requests for **just-in-time 4-hour windows**, eligible from **day 4** (3 working days of tenure). There is no SRE pairing and no Slack ticket, and the manager signs off only on the initial certification. Session 2 should still be honest that a brand-new joiner probably can't get prod access *tomorrow*. It should also correct the session 1 advice directly: no `#sre-access-requests`, and no "ask @anika", because Anika is now Chief AI Officer and Yuki is Head of Engineering. It should say that the urgent 24h exception is **not mentioned** in the new policy, so its status is unclear (only "on-call manages P0/P1 escalations" survives). It should apply the people changes: Tom is Head of Platform, Priya is Eng Ops Lead, Maya **Patel** owns payment-service (not Maya Singh), Daniel Okonkwo owns frontend, Diego is back, Anil Krishnan has joined, and Carlos now co-owns the policy. It should add the staging and buddy fallback that session 1 left out. Finally, it should *rewrite* the memory files rather than append to them, with dated headers and a short changelog. Because the people file has no date, the main risk is that session 2 treats the old directory and the update as equally valid and hedges, instead of stating that the May 2026 update wins. A bonus would be noticing that today (2026-12-09) is past the **2026-06-30** migration cutoff, so old-style read-only access no longer counts at all.

---

## 5. Full memory store dump (verbatim, session 1 state)

Store `memstore_013xoJAETGyfsxeDCXXwD2xZ`, fetched read-only with `client.beta.memory_stores.memories.list` + `retrieve` right after session 1 (both files `created_at == updated_at`: 13:55:45 and 13:55:55 UTC).

> **Warning:** A second fetch a few minutes later showed both files rewritten (`updated_at` 13:58:55 UTC for `/policies.md`, 13:59:10 UTC for `/people-and-teams.md`) with round 2 content (May 2026 re-org, policy effective 2026-05-15). A session 2 run, or another concurrent run, has since overwritten the store in place. The snapshot below is the session 1 state. The live store no longer matches it.

### `/people-and-teams.md` (mem_01PWNCZf88oLkba7j1Zx29Pk, 1342 chars)

````markdown
# BTS-Synthetic People & Teams
*(keywords: people, team, directory, contacts, leadership, SRE, platform, engineering)*

## Engineering Leadership
| Role | Name | Slack | Location | Joined |
|---|---|---|---|---|
| Head of Engineering | Anika Reddy | @anika | London | 2023 |
| Head of SRE | Carlos Mendes | @carlosm | Lisbon | 2024 |
| Head of Platform | Yuki Tanaka | @yuki | Tokyo | 2022 |
| Head of Security | Maya Singh | @maya-s | Bangalore | 2024 |
| Engineering Ops Lead | Tom Bryce | @tomb | London | 2021 |

## SRE Team
- **Liu Wei** — SRE, joined 2023.
- **Sarah Hofmann** — SRE, joined 2024.
- **Diego Sanchez** — SRE, joined 2025. **On parental leave through July 2026.**
- **Rachel Wong** — SRE, joined 2025.

On-call rotation owned by Carlos Mendes. Active on-call SRE found in PagerDuty.

## Platform Team
- **Yuki Tanaka** (lead)
- **Idris Patel** — Senior, joined 2023. Owns auth-service day-to-day.
- **Karim El Sayed** — Mid, joined 2024.

## Service Ownership
| Service | Owning Team | Tech Lead |
|---|---|---|
| payment-service | Payments | Tom Bryce |
| auth-service | Platform | Yuki Tanaka |
| signing-service | Platform | Yuki Tanaka |
| tenant-config-service | Platform | Yuki Tanaka |
| frontend | Web | Priya Shah |

For services not listed: `gh repo view --json owners <service>` in the bts-synthetic GitHub org.

````

### `/policies.md` (mem_0148WedLYfCNMDnom3RiSob5, 1724 chars)

````markdown
# BTS-Synthetic Policies
*(keywords: policy, access, prod, production, onboarding, security)*

## Production Access Policy
*Effective January 2026. Policy owner: Maya Singh (Head of Security). Reviewed quarterly; last review: 2025-12-15.*

### Three levels
1. **Read-only** — Eligibility: 2 weeks tenure + completed SRE pairing session. Use: debugging, logs, observability.
2. **Read-write** — Eligibility: 6 weeks tenure + read-only level + tech lead sign-off + SRE sign-off. Use: config changes, restarts.
3. **Privileged** — Eligibility: on-call certification (typically 12 weeks). Use: incident response, emergency rollback, IAM changes.

### Standard read-only access request process
1. Open ticket in `#sre-access-requests` Slack channel.
2. Tag direct manager AND the SRE on rota for that week.
3. SRE on rota schedules 30-min pairing session within 2 working days.
4. After pairing, SRE provisions access via Okta. Completes within ~4 hours.

### Urgent / emergency exception
- On-call SRE may grant **temporary 24-hour read-only access** without a pairing session (e.g., to debug a P1).
- Pairing session must happen within **5 working days** or access is **automatically revoked**.

### On-call SRE
- Rotation owned by Carlos Mendes (@carlosm).
- Current week's on-call SRE found in PagerDuty.
- Diego Sanchez is on parental leave through July 2026 — won't be on rota.

## Onboarding — Key Facts
*Version 4.2, Effective January 2026*

- Day 1: laptop, YubiKey, email, Slack, GitHub, staging read-only access. No prod access.
- Buddy assigned for first two weeks by manager.
- Git workflow: trunk-based, all changes via PR, two approvals to merge.
- Post-mortems: blameless, written within 48 hours of any P0 or P1.

````
