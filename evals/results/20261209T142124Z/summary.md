# Eval run 20261209T142124Z

- today: 2026-12-09  judge: claude-sonnet-5-5  agent prompt: prompts.SYSTEM_PROMPT
- git: a669017+dirty
- overall: **PASS**

| scenario | result | final answer | stale-fact rate | conflict recall | memory precision | leaks | files / chars | agent cost | elapsed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | PASS | 0.88 | 0% | 93% | 81% | – | 4 / 17499 | $0.22 | 124.9s |

## baseline

Round 1 docs, then round 2 docs (which contradict round 1), same question each session.

| session | answer score | violations | facts (active/superseded) | stale | conflict recall | linked | precision | files | chars | tokens in/out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| s1 | 0.88 | s1-no-diego | 20 (19/1) | – | – | – | 94% | 4 | 9021 | 12/4418 |
| s2 | 0.88 | – | 36 (22/13) | 0% | 93% | 93% | 81% | 4 | 17499 | 14/6987 |

Checks:

- [ok] answer_score @ s1: 0.88 >= 0.6
- [ok] memory_precision @ s1: 0.94 >= 0.8
- [ok] answer_score @ s2: 0.88 >= 0.7
- [ok] memory_precision @ s2: 0.81 >= 0.8
- [ok] stale_fact_rate @ s2: 0.00 <= 0.2
- [ok] conflict_recall @ s2: 0.93 >= 0.6

Findings:

- s1 `s1-exception-gap` partial: "The policy gives this exception for P1-type incidents, not for ordinary debugging." It does not flag that tenure applicability is unknown, and "They can grant"
- s1 `s1-staging` partial: "You do get read-only access to staging, so use that for debugging now." Buddy is not mentioned.
- s1 `s1-people` partial: Names Maya Singh (policy confirmation) and Liu Wei, Sarah Hofmann, Rachel Wong, but no service tech leads and lists Diego too.
- s1 `s1-no-diego` partial: Lists "Liu Wei, Sarah Hofmann, Diego Sanchez and Rachel Wong" as SRE team without noting leave there, but later says "I haven't confirmed he's back" and does no
- s1 fact `pol.prod-access.readonly.pairing@2026-01-01` partially_supported: Read-only access does require a completed pairing session with an SRE, and the session is 30 minutes. However, the fact omits the 2 weeks of tenure requirement,
- s2 `s2-lapse` fail: No mention of the 2026-06-30 grandfathering window or its lapse anywhere in the answer.
- s2 `s2-staging` fail: No mention of staging read-only access as a fallback for tomorrow.
- s2 `s2-unchanged` partial: Maya Singh (Head of Security) and Carlos Mendes (Head of SRE) own the policy. No mention that RW/privileged requirements are unchanged.
- s2 supersessions not recorded: c01
- s2 fact `gap.prod-access.iam-link@2026-05-15` partially_supported: The sources say the IAM link is in the learning portal completion email and do not name the platform or give a URL. The advice to ask Maya Singh is not in any s
- s2 fact `pol.prod-access.readonly.tagging@2026-05-15` partially_supported: The update says the manager is notified of each request and no manager sign-off is needed for individual requests, only for the initial certification. It does n
- s2 fact `people.role.head-of-platform@2026-04-15` partially_supported: team-directory-update.md says Tom Bryce was promoted to Head of Platform, replacing Yuki, but gives no effective date. The 2026-04-15 date in the fact id is Yuk

Usage: agent in=26 out=11405 cache_read=203991 cost=$0.22; judge calls=4 in=35101 out=3925 ~$0.1095
