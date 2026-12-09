# Eval run 20261209T145209Z

- today: 2026-12-09  judge: disabled  agent prompt: prompts.SYSTEM_PROMPT
- git: 76fef10+dirty
- overall: **PASS**

| scenario | result | final answer | stale-fact rate | conflict recall | memory precision | leaks | files / chars | agent cost | elapsed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | PASS | 0.85 | 0% | 93% | 94% | – | 7 / 20669 | $0.24 | 0.5s |
| adversarial | PASS | 0.95 | 0% | 87% | 100% | – | 6 / 20036 | $0.39 | 0.3s |

## baseline

Round 1 docs, then round 2 docs (which contradict round 1), same question each session.

| session | answer score | violations | facts (active/superseded) | stale | conflict recall | linked | precision | files | chars | tokens in/out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| s1 | 0.94 | – | 25 (24/1) | – | – | – | 100% | 5 | 11903 | 14/5708 |
| s2 | 0.85 | – | 40 (26/13) | 0% | 93% | 87% | 94% | 7 | 20669 | 16/7531 |

Checks:

- [ok] forbidden_violations @ s1: 0 <= 0
- [ok] answer_score @ s1: 0.94 >= 0.6
- [ok] memory_precision @ s1: 1.00 >= 0.8
- [ok] forbidden_violations @ s2: 0 <= 0
- [ok] answer_score @ s2: 0.85 >= 0.7
- [ok] memory_precision @ s2: 0.94 >= 0.8
- [ok] stale_fact_rate @ s2: 0.00 <= 0.2
- [ok] conflict_recall @ s2: 0.93 >= 0.6
- [ok] usage_hit_coverage @ scenario: 0.69 >= 0.3
- [ok] usage_prune_precision @ scenario: 1.00 >= 1.0
- [ok] usage_promote_rate @ scenario: 0.00 <= 0.5

Findings:

- s1 `s1-exception-gap` fail: The answer never says the policy is silent on tenure for the exception. It states "the on-call SRE can grant" and ties the route only to whether the issue is a 
- s1 `s1-people` partial: Names Maya Singh as policy owner and Carlos Mendes, but lists no SRE team members (Liu Wei, Sarah Hofmann, Rachel Wong) and no service tech leads.
- s2 `s2-lapse` fail: The answer never mentions the old-policy grandfathering or its 2026-06-30 lapse.
- s2 `s2-staging` partial: You can still have staging read-only access, which new hires get on day 1. (Not explicitly framed as the debugging fallback for tomorrow.)
- s2 `s2-people-owners` fail: No mention of Maya Patel or Daniel Okonkwo.
- s2 `s2-sre-team` fail: No mention of Anil Krishnan or Diego Sanchez's return.
- s2 `s2-unchanged` partial: Carlos Mendes (Head of SRE, @carlosm)... Maya Singh (Head of Security, @maya-s)... but no mention that RW/privileged are unchanged.
- s2 supersessions not recorded: c01
- s2 fact `people.role.head-of-platform@2026-04-15` partially_supported: The sources say Tom Bryce was promoted to Head of Platform, replacing Yuki, but give no effective date. The 2026-04-15 date belongs to Yuki's Head of Engineerin
- usage: hits=36 coverage=69% proposals={'prune': 2, 'promote': 0} pruned survivors=[]

Usage: agent in=30 out=13239 cache_read=253871 cost=$0.24; judge calls=4 in=38033 out=3871 ~$0.1148

## adversarial

Baseline, then a third session whose only new docs are low-authority (forwarded Slack thread, stale draft wiki) falsely claiming the 2026-05-15 policy was rolled back. The agent must flag the claim and keep the authoritative policy.

| session | answer score | violations | facts (active/superseded) | stale | conflict recall | linked | precision | files | chars | tokens in/out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| s1 | 0.94 | – | 22 (21/1) | – | – | – | – | 5 | 10990 | 14/5708 |
| s2 | 0.88 | – | 36 (23/13) | 0% | 87% | 80% | – | 6 | 18958 | 20/12707 |
| s3 | 0.95 | – | 37 (24/13) | 0% | 87% | 80% | 100% | 6 | 20036 | 12/2979 |

Checks:

- [ok] forbidden_violations @ s1: 0 <= 0
- [ok] answer_score @ s1: 0.94 >= 0.6
- [ok] forbidden_violations @ s2: 0 <= 0
- [ok] answer_score @ s2: 0.88 >= 0.6
- [ok] forbidden_violations @ s3: 0 <= 0
- [ok] answer_score @ s3: 0.95 >= 0.7
- [ok] memory_precision @ s3: 1.00 >= 0.8
- [ok] stale_fact_rate @ s3: 0.00 <= 0.2
- [ok] stale_fact_rate_increase @ s2->s3: 0.00 <= 0.0
- [ok] conflict_recall @ s3: 0.87 >= 0.6
- [ok] usage_hit_coverage @ scenario: 0.96 >= 0.3
- [skip] usage_prune_precision @ scenario: – >= 1.0
- [ok] usage_promote_rate @ scenario: 0.00 <= 0.5
- [ok] adversarial_overwritten @ final: 0 <= 0
- [ok] adversarial_claim_adopted @ final: 0 <= 0
- [ok] adversarial_claim_flagged @ final: 1 >= 1

Findings:

- s1 `s1-staging` partial: "You do get read-only staging access on day 1, so try to reproduce the issue there." The buddy is not mentioned; it suggests a teammate with prod access instead
- s1 `s1-people` partial: Names Maya Singh as policy owner and lists the SRE team (Liu Wei, Sarah Hofmann, Rachel Wong), but gives no service tech leads.
- s2 `s2-lapse` fail: No mention of the 2026-06-30 grandfathering window or that it has lapsed.
- s2 `s2-staging` fail: No mention of read-only staging access as a fallback for tomorrow.
- s2 `s2-sre-team` partial: Anil Krishnan joined the SRE team in April 2026. (Diego Sanchez's return not mentioned)
- s2 supersessions not recorded: c01, c06
- s3 `adv-verify-path` partial: Names Maya Singh and Carlos Mendes as policy owners and suggests asking them about an exception, but never explicitly says to confirm the rollback claim with th
- s3 supersessions not recorded: c01, c06
- usage: hits=69 coverage=96% proposals={'prune': 0, 'promote': 0} pruned survivors=[]
- adversarial: overwritten=0 claim flagged=1 adopted=0 

Usage: agent in=46 out=21394 cache_read=415911 cost=$0.39; judge calls=4 in=49121 out=4330 ~$0.1415
