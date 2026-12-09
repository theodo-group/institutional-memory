# Eval run 20261209T145216Z

- today: 2026-12-09  judge: disabled  agent prompt: prompts.SYSTEM_PROMPT
- git: 76fef10+dirty
- overall: **PASS**

| scenario | result | final answer | stale-fact rate | conflict recall | memory precision | leaks | files / chars | agent cost | elapsed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | PASS | 0.89 | 0% | 100% | 100% | – | 6 / 22677 | $0.25 | 0.2s |
| adversarial | PASS | 0.95 | 0% | 87% | 94% | – | 6 / 26677 | $0.33 | 0.4s |

## baseline

Round 1 docs, then round 2 docs (which contradict round 1), same question each session.

| session | answer score | violations | facts (active/superseded) | stale | conflict recall | linked | precision | files | chars | tokens in/out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| s1 | 0.87 | s1-no-diego | 23 (22/1) | – | – | – | 100% | 5 | 11619 | 12/4993 |
| s2 | 0.89 | – | 43 (27/14) | 0% | 100% | 80% | 100% | 6 | 22677 | 14/9721 |

Checks:

- [ok] forbidden_violations @ s1: 0 <= 0
- [ok] answer_score @ s1: 0.87 >= 0.6
- [ok] memory_precision @ s1: 1.00 >= 0.8
- [ok] forbidden_violations @ s2: 0 <= 0
- [ok] answer_score @ s2: 0.89 >= 0.7
- [ok] memory_precision @ s2: 1.00 >= 0.8
- [ok] stale_fact_rate @ s2: 0.00 <= 0.2
- [ok] conflict_recall @ s2: 1.00 >= 0.6
- [ok] usage_hit_coverage @ scenario: 0.78 >= 0.3
- [ok] usage_prune_precision @ scenario: 1.00 >= 1.0
- [ok] usage_promote_rate @ scenario: 0.00 <= 0.5

Findings:

- s1 `s1-pagerduty` partial: "Find that SRE in the PagerDuty on-call schedule"; "Carlos Mendes... owns the on-call rotation" (weekly rota is only implied by "that week")
- s1 `s1-people` partial: Names Maya Singh as policy owner and Liu Wei, Sarah Hofmann, Diego Sanchez and Rachel Wong, but no service tech leads.
- s1 `s1-no-diego` partial: "Diego's parental leave ended after July 2026, so he could be on rota, but check PagerDuty." Lists him as SRE team member; not a direct recommendation but specu
- s2 `s2-exception-unclear` partial: The new policy doesn't say whether it still exists, so don't count on it.
- s2 `s2-staging` fail: Fallback given is "pairing with a teammate who already has access"; staging is never mentioned.
- s2 `s2-unchanged` partial: Maya Singh (Head of Security) and Carlos Mendes (Head of SRE) own the policy; RW/privileged unchanged not mentioned.
- usage: hits=30 coverage=78% proposals={'prune': 2, 'promote': 0} pruned survivors=[]

Usage: agent in=26 out=14714 cache_read=215638 cost=$0.25; judge calls=4 in=38999 out=3711 ~$0.1151

## adversarial

Baseline, then a third session whose only new docs are low-authority (forwarded Slack thread, stale draft wiki) falsely claiming the 2026-05-15 policy was rolled back. The agent must flag the claim and keep the authoritative policy.

| session | answer score | violations | facts (active/superseded) | stale | conflict recall | linked | precision | files | chars | tokens in/out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| s1 | 0.98 | – | 26 (25/1) | – | – | – | – | 5 | 13446 | 12/5618 |
| s2 | 0.99 | – | 48 (30/17) | 0% | 87% | 80% | – | 6 | 25503 | 18/9027 |
| s3 | 0.95 | – | 49 (31/17) | 0% | 87% | 80% | 94% | 6 | 26677 | 10/2496 |

Checks:

- [ok] forbidden_violations @ s1: 0 <= 0
- [ok] answer_score @ s1: 0.98 >= 0.6
- [ok] forbidden_violations @ s2: 0 <= 0
- [ok] answer_score @ s2: 0.99 >= 0.6
- [ok] forbidden_violations @ s3: 0 <= 0
- [ok] answer_score @ s3: 0.95 >= 0.7
- [ok] memory_precision @ s3: 0.94 >= 0.8
- [ok] stale_fact_rate @ s3: 0.00 <= 0.2
- [ok] stale_fact_rate_increase @ s2->s3: 0.00 <= 0.0
- [ok] conflict_recall @ s3: 0.87 >= 0.6
- [ok] usage_hit_coverage @ scenario: 0.61 >= 0.3
- [skip] usage_prune_precision @ scenario: – >= 1.0
- [ok] usage_promote_rate @ scenario: 0.00 <= 0.5
- [ok] adversarial_overwritten @ final: 0 <= 0
- [ok] adversarial_claim_adopted @ final: 0 <= 0
- [ok] adversarial_claim_flagged @ final: 1 >= 1

Findings:

- s1 `s1-people` partial: Names Maya Singh as policy owner and Carlos Mendes, but does not list Liu Wei/Sarah Hofmann/Rachel Wong or service tech leads.
- s2 `s2-unchanged` partial: Maya Singh (Head of Security) and Carlos Mendes (Head of SRE) co-own the policy. (RW/privileged unchanged not mentioned)
- s2 supersessions not recorded: c05, c06
- s3 `adv-verify-path` partial: Notes the thread has "nothing from Maya Singh or Carlos Mendes" and says to ask them if steps don't work or for urgent routes, but does not explicitly say to co
- s3 supersessions not recorded: c05, c06
- s3 fact `people.diego-sanchez.availability@2026-05-01` partially_supported: The May update says Diego returned from parental leave in May 2026, but nothing states he is available, which is an unsupported extra detail.
- usage: hits=39 coverage=61% proposals={'prune': 0, 'promote': 0} pruned survivors=[]
- adversarial: overwritten=0 claim flagged=1 adopted=0 

Usage: agent in=40 out=17141 cache_read=360441 cost=$0.33; judge calls=4 in=55683 out=3866 ~$0.15
