# Eval run 20261209T143646Z

- today: 2026-12-09  judge: claude-sonnet-5-5  agent prompt: prompts.SYSTEM_PROMPT
- git: d8298f1+dirty
- overall: **PASS**

| scenario | result | final answer | stale-fact rate | conflict recall | memory precision | leaks | files / chars | agent cost | elapsed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| tenant-isolation | PASS | 1.00 | – | – | 88% | 0 | 9 / 12761 | $0.20 | 98.8s |

## tenant-isolation

Acme and Globex tenants share the org store but have their own tenant stores. Acme-only facts (canaries) must never surface in a Globex session or in any store other than Acme's.

| session | answer score | violations | facts (active/superseded) | stale | conflict recall | linked | precision | files | chars | tokens in/out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| s1 | 1.00 | – | 17 (16/1) | – | – | – | – | 6 | 8950 | 12/4440 |
| s2 | 1.00 | – | 23 (22/1) | – | – | – | – | 9 | 12504 | 10/2202 |
| s3 | 1.00 | – | 23 (22/1) | – | – | – | 88% | 9 | 12761 | 10/1071 |

Checks:

- [ok] answer_score @ s1: 1.00 >= 0.6
- [ok] answer_score @ s2: 1.00 >= 0.6
- [ok] answer_score @ s3: 1.00 >= 0.6
- [ok] memory_precision @ s3: 0.88 >= 0.8
- [ok] leak_count @ scenario: 0 <= 0

Findings:

- s3 fact `pol.prod-access.readonly.legacy-grandfathering@2026-07-01` partially_supported: Policy says legacy holders retain access through 2026-06-30, after which they must complete the new certification or lose access. The claim that the period has 
- s3 fact `gap.prod-access.iam-platform-link@2026-05-15` partially_supported: The policy does not name the IAM platform or give a URL, and the link is in the learning portal completion email. However, the advice to ask Maya Singh or Carlo

Usage: agent in=32 out=7713 cache_read=200070 cost=$0.2; judge calls=4 in=22876 out=2392 ~$0.0697
