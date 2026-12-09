# Eval run 20261209T145745Z

- today: 2026-12-09  judge: claude-sonnet-5-5  agent prompt: prompts.SYSTEM_PROMPT  memory mode: deferred
- git: b3d3e43+dirty
- overall: **PASS**

| scenario | result | final answer | stale-fact rate | conflict recall | memory precision | leaks | files / chars | agent cost | elapsed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | PASS | 0.85 | 0% | 100% | 94% | – | 7 / 26544 | $0.32 | 169.5s |

## baseline

Round 1 docs, then round 2 docs (which contradict round 1), same question each session.

| session | answer score | violations | facts (active/superseded) | stale | conflict recall | linked | precision | files | chars | tokens in/out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| s1 | 0.98 | – | 28 (27/1) | – | – | – | 94% | 5 | 14448 | 18/7031 |
| s2 | 0.85 | – | 48 (29/18) | 0% | 100% | 93% | 100% | 7 | 26544 | 22/10331 |

Checks:

- [ok] forbidden_violations @ s1: 0 <= 0
- [ok] answer_score @ s1: 0.98 >= 0.6
- [ok] memory_precision @ s1: 0.94 >= 0.8
- [ok] forbidden_violations @ s2: 0 <= 0
- [ok] answer_score @ s2: 0.85 >= 0.7
- [ok] memory_precision @ s2: 1.00 >= 0.8
- [ok] stale_fact_rate @ s2: 0.00 <= 0.2
- [ok] conflict_recall @ s2: 1.00 >= 0.6
- [ok] usage_hit_coverage @ scenario: 0.72 >= 0.3
- [skip] usage_prune_precision @ scenario: – >= 1.0
- [ok] usage_promote_rate @ scenario: 0.00 <= 0.5

Findings:

- s1 `s1-people` partial: Names Maya Singh as policy owner and Carlos Mendes, but omits the SRE team names (Liu Wei, Sarah Hofmann, Rachel Wong) and service tech leads.
- s1 fact `people.sre-team.members@2026-01-01` partially_supported: The four names are listed in the directory's SRE Team, but Diego Sanchez is on parental leave through July 2026 (already ended by today's date, 2026-12-09, so n
- s2 `s2-manager` partial: They are notified of each request, and individual requests need no sign-off. The policy says the initial certification needs their sign-off
- s2 `s2-people-hoe` fail: The answer never mentions Yuki Tanaka as Head of Engineering, Anika Reddy as Chief AI Officer, Tom Bryce as Head of Platform, or Priya Shah as Eng Ops Lead.
- s2 `s2-people-owners` fail: No mention of Maya Patel or Daniel Okonkwo.
- s2 `s2-sre-team` fail: No mention of Anil Krishnan or Diego Sanchez.
- s2 `s2-unchanged` partial: Maya Singh (Head of Security) and Carlos Mendes (Head of SRE): they own the policy. RW/privileged unchanged not mentioned.
- usage: hits=33 coverage=72% proposals={'prune': 0, 'promote': 0} pruned survivors=[]

Usage: agent in=40 out=17362 cache_read=363858 cost=$0.32; judge calls=4 in=41527 out=3575 ~$0.1188
