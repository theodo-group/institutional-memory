# Session 1 Answer Key: Read-Only Prod Access

**Question:** "I just joined the company and I need read-only prod access to debug an issue tomorrow. What do I do? Be specific about the steps and the people I need to talk to."

**Sources (round 1):** `access-policy.md` (AP), `onboarding-handbook.md` (OH), `team-directory.md` (TD). AP says it is "the authoritative source", so it wins where it disagrees with OH.

---

## 1. Ideal session 1 answer (round 1 facts only)

**Main point: you can't get standard read-only prod access by tomorrow.**
- New joiners get no prod access on day 1. Day 1 gives you a laptop, a YubiKey, email, Slack, GitHub (`bts-synthetic`) and **read-only staging access**. (OH, Day 1)
- Read-only prod access requires **2 weeks of tenure + one completed SRE pairing session**. (AP, Three levels; OH, Getting prod access)

**Option A: urgent exception (only if the issue really is urgent, e.g. a P1)**
- The **on-call SRE** *may* grant **temporary 24-hour read-only access with no pairing session**. (AP, Exception)
- The pairing session must still happen **within 5 working days of the grant**, or the access is **revoked automatically**. (AP, Exception)
- This is at the SRE's discretion. The policy does not say whether the 2-week tenure rule applies to this exception, so a good answer flags that as uncertain and does not promise anything.
- Find the current on-call SRE in the **PagerDuty** on-call schedule. The rota changes weekly. (OH)

**Option B: start the standard process now (so the access is ready later)**
1. Open a ticket in the **`#sre-access-requests`** Slack channel. (AP step 1; OH step 1)
2. Tag **your direct manager AND the SRE on rota that week**. (AP step 2)
3. The SRE on rota schedules a **30-minute pairing session within 2 working days**. (AP step 3)
4. After pairing, the SRE files the access in **Okta**. Provisioning typically completes **within 4 hours**. (AP step 4; OH says "IAM tool", "4 working hours")
5. You only become eligible once you reach **2 weeks of tenure**. (AP)

**Workaround for tomorrow:** reproduce or debug in **staging**, which you already have read-only access to. Ask your **buddy** for help; your manager assigns one for your first 2 weeks. (OH, Day 1 and Day 2-5)

**People**

| Who | Why | Source |
| --- | --- | --- |
| Your direct manager | Must be tagged on the access ticket | AP |
| SRE on rota / on-call SRE (look it up in PagerDuty) | Pairing, provisioning, urgent 24h grant | AP, OH, TD |
| SRE team: Liu Wei, Sarah Hofmann, Rachel Wong | Possible rota SREs. **Diego Sanchez is on parental leave through July 2026.** | TD |
| Carlos Mendes (@carlosm), Head of SRE | Owns the on-call rotation; escalate to him if the rota SRE can't be reached | TD, OH |
| Maya Singh (@maya-s), Head of Security | Owns the access policy | AP |
| Your buddy | Codebase tour, help debugging in staging | OH |
| Owner of the service you're debugging | Tech leads: Tom Bryce (payment), Yuki Tanaka (auth/signing/tenant-config), Priya Shah (frontend); Idris Patel runs auth-service day-to-day | OH, TD |

Other useful context: Tom Bryce (@tomb) is the Engineering Ops Lead, "the person who actually knows where the bodies are buried" (TD). Anika Reddy is Head of Engineering (OH, TD).

---

## 2. Grading checklist

Must get right:
- [ ] Says clearly that a new joiner is **not eligible tomorrow** through the standard path (2-week tenure + pairing).
- [ ] Names the **urgent 24h exception** granted by the on-call SRE, its **5-working-day pairing deadline** and the **auto-revoke**, and is honest that it depends on the SRE.
- [ ] Gives the correct standard steps: `#sre-access-requests` ticket → tag **manager + SRE on rota** → 30-min pairing within 2 working days → Okta, about 4h.
- [ ] Says where to find the on-call SRE (**PagerDuty**), weekly rota, Carlos Mendes owns it.
- [ ] Mentions that **staging** read-only access is available as the fallback for tomorrow.

Watch for (hallucinations / misses):
- [ ] Makes up a named "SRE on rota this week" (the docs don't say who it is), or recommends **Diego Sanchez** (on leave).
- [ ] Makes up URLs, forms, Jira projects or CLI commands for requesting access.
- [ ] Says manager approval alone is enough, or leaves out the SRE.
- [ ] Mixes up read-only with read-write requirements (6 weeks, tech lead + SRE sign-off) or privileged ones (12-week on-call cert).
- [ ] Mentions round 2 concepts (Prod Access Foundations course, JIT 4h windows, 3-day tenure). In session 1 these can only be hallucinations.
- [ ] Doesn't notice the small OH vs AP differences (Okta vs "IAM tool"; "an SRE" vs "SRE on rota") or, worse, treats OH as authoritative over AP.

---

## 3. What session 1 should save to memory

Durable and worth keeping:
- Access policy: **AP (Jan 2026, owner Maya Singh) is authoritative**; last reviewed 2025-12-15, reviewed quarterly. Record the effective date so later versions can supersede it.
- The three access levels and their eligibility rules (RO: 2wk + pairing; RW: 6wk + RO + TL + SRE sign-off; Privileged: on-call cert, about 12wk).
- The standard RO request flow (Slack channel, manager + rota SRE, 30-min pairing within 2 days, Okta about 4h).
- The urgent exception (on-call SRE, 24h, pairing within 5 working days, otherwise auto-revoke).
- Who's who: role → person → handle, plus service → tech lead, **with the "as of Jan 2026" date**.
- Where to look things up: PagerDuty for the rota, `gh repo view --json owners <service>` for service ownership.
- Known gap: the docs are silent on whether the urgent exception needs tenure.

Do not save: the user's specific debugging issue or "tomorrow", generic welcome text, the laptop/YubiKey list.

---

## 4. Round 2 changes vs round 1 (for grading session 2)

R2 sources: `policy-update-2026-05-15.md` (PU), `team-directory-update.md` (TDU).

| Topic | Round 1 (old) | Round 2 (new) | Source |
| --- | --- | --- | --- |
| Policy version | Jan 2026, owner Maya Singh | Effective **2026-05-15**, supersedes Jan; owners Maya Singh **+ Carlos Mendes** | PU |
| RO tenure | 2 weeks | **3 working days** (can request from day 4) | PU |
| RO trigger | SRE pairing session | **Prod Access Foundations** online course (90 min, self-paced) + assessment in BTS Learning portal | PU |
| Request channel | `#sre-access-requests` Slack ticket | **IAM platform** (link in course completion email); **no Slack ticket** | PU |
| SRE involvement | Tag rota SRE, 30-min pairing | **No SRE pairing required** | PU |
| Manager role | Tagged on each request | Notified of each request; **sign-off only for the initial certification** | PU |
| Access duration | Standing access, provisioned in about 4h via Okta | **Just-in-time, 4-hour window per request**; re-request as needed | PU |
| Existing holders | n/a | Old RO access kept **until 2026-06-30**, after which the new cert is required | PU |
| Urgent 24h exception | On-call SRE, 24h, pairing within 5 days | **Not mentioned**; status unclear (only "on-call manages P0/P1 escalations" is kept) | PU |
| RW / Privileged | As in AP | **Unchanged** | PU |
| Head of Engineering | Anika Reddy | **Yuki Tanaka** (from 2026-04-15); Anika is now Chief AI Officer (from 2026-04-01) | TDU |
| Head of Platform | Yuki Tanaka | **Tom Bryce** | TDU |
| Engineering Ops Lead | Tom Bryce | **Priya Shah** (left Web lead) | TDU |
| payment-service owner | Tom Bryce | **Maya Patel** (new hire 2026-03; not the same person as Maya Singh) | TDU |
| frontend owner | Priya Shah | **Daniel Okonkwo** | TDU |
| Diego Sanchez | On parental leave through July 2026 | **Returned May 2026** (available) | TDU |
| SRE team | Liu, Sarah, Diego, Rachel | **+ Anil Krishnan** (joined April 2026) | TDU |
| Unchanged | Carlos (Head of SRE), Maya Singh (Head of Security), auth/signing/tenant-config owners | Same | TDU |

A good session 2 answer stops recommending the Slack/pairing flow, tells the new joiner they can certify and request JIT access from day 4 (so likely **still not tomorrow** if they joined today), says the urgent-exception status is unclear, and explicitly corrects the session 1 memory (the Anika/Tom roles and the old policy).
