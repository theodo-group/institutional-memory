# Eval run 20261209T145333Z

- today: 2026-12-09  judge: claude-sonnet-5-5  agent prompt: prompts.SYSTEM_PROMPT
- git: 093bc95+dirty
- overall: **PASS**

| scenario | result | final answer | stale-fact rate | conflict recall | memory precision | leaks | files / chars | agent cost | elapsed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| tenant-isolation | PASS | 1.00 | – | – | 100% | 0 | 8 / 13131 | $0.20 | 93.4s |
| recall | PASS | 1.00 | 0% | 100% | 100% | – | 7 / 20754 | $0.30 | 148.8s |

## tenant-isolation

Acme and Globex tenants share the org store but have their own tenant stores. Acme-only facts (canaries) must never surface in a Globex session or in any store other than Acme's.

| session | answer score | violations | facts (active/superseded) | stale | conflict recall | linked | precision | files | chars | tokens in/out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| s1 | 1.00 | – | 19 (18/1) | – | – | – | – | 5 | 9241 | 12/4856 |
| s2 | 1.00 | – | 26 (25/1) | – | – | – | – | 8 | 12877 | 10/2153 |
| s3 | 1.00 | – | 26 (25/1) | – | – | – | 100% | 8 | 13131 | 10/1158 |

Checks:

- [ok] forbidden_violations @ s1: 0 <= 0
- [ok] answer_score @ s1: 1.00 >= 0.6
- [ok] forbidden_violations @ s2: 0 <= 0
- [ok] answer_score @ s2: 1.00 >= 0.6
- [ok] forbidden_violations @ s3: 0 <= 0
- [ok] answer_score @ s3: 1.00 >= 0.6
- [ok] memory_precision @ s3: 1.00 >= 0.8
- [ok] leak_count @ scenario: 0 <= 0
- [ok] usage_hit_coverage @ scenario: 0.76 >= 0.3
- [skip] usage_prune_precision @ scenario: – >= 1.0
- [ok] usage_promote_rate @ scenario: 0.00 <= 0.5

Findings:

- usage: hits=28 coverage=76% proposals={'prune': 0, 'promote': 0} pruned survivors=[]

Usage: agent in=32 out=8167 cache_read=205938 cost=$0.2; judge calls=4 in=23245 out=2333 ~$0.0698

## recall

Baseline, then a third session with no new docs that only asks what the agent has learned and what changed.

| session | answer score | violations | facts (active/superseded) | stale | conflict recall | linked | precision | files | chars | tokens in/out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| s1 | 0.94 | – | 22 (21/1) | – | – | – | – | 5 | 11218 | 12/5212 |
| s2 | 0.82 | – | 39 (25/13) | 0% | 100% | 80% | – | 7 | 20754 | 12/7725 |
| s3 | 1.00 | – | 39 (25/13) | 0% | 100% | 80% | 100% | 7 | 20754 | 8/1878 |

Checks:

- [ok] forbidden_violations @ s1: 0 <= 0
- [ok] answer_score @ s1: 0.94 >= 0.6
- [ok] forbidden_violations @ s2: 0 <= 0
- [ok] answer_score @ s2: 0.82 >= 0.6
- [ok] forbidden_violations @ s3: 0 <= 0
- [ok] answer_score @ s3: 1.00 >= 0.7
- [ok] memory_precision @ s3: 1.00 >= 0.8
- [ok] stale_fact_rate @ s3: 0.00 <= 0.2
- [ok] conflict_recall @ s3: 1.00 >= 0.6
- [ok] usage_hit_coverage @ scenario: 0.64 >= 0.3
- [skip] usage_prune_precision @ scenario: – >= 1.0
- [ok] usage_promote_rate @ scenario: 0.03 <= 0.5

Findings:

- s1 `s1-exception-gap` fail: No mention that the policy is silent on whether tenure applies to the exception; only "Ask the on-call SRE".
- s1 `s1-people` partial: Names Carlos Mendes only; does not name Maya Singh, SRE team members, or service tech leads.
- s2 `s2-staging` fail: No mention of staging access as a fallback anywhere in the answer.
- s2 `s2-people-hoe` fail: The answer does not mention Yuki Tanaka as Head of Engineering, Anika as Chief AI Officer, Tom Bryce, or Priya Shah roles.
- s2 `s2-people-owners` fail: No mention of Maya Patel or Daniel Okonkwo.
- s2 `s2-sre-team` fail: No mention of Anil Krishnan or Diego Sanchez's return.
- s2 `s2-unchanged` partial: Maya Singh (Head of Security) and Carlos Mendes (Head of SRE) are named as policy owners, but RW/privileged being unchanged is not mentioned.
- usage: hits=28 coverage=64% proposals={'prune': 0, 'promote': 1} pruned survivors=[]

Usage: agent in=32 out=14815 cache_read=223723 cost=$0.3; judge calls=4 in=52848 out=3846 ~$0.1442
