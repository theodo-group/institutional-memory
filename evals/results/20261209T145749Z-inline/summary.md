# Eval run 20261209T145749Z

- today: 2026-12-09  judge: claude-sonnet-5-5  agent prompt: prompts.SYSTEM_PROMPT  memory mode: inline
- git: b3d3e43+dirty
- overall: **PASS**

| scenario | result | final answer | stale-fact rate | conflict recall | memory precision | leaks | files / chars | agent cost | elapsed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | PASS | 0.93 | 0% | 100% | 100% | – | 8 / 26401 | $0.32 | 176.2s |

## baseline

Round 1 docs, then round 2 docs (which contradict round 1), same question each session.

| session | answer score | violations | facts (active/superseded) | stale | conflict recall | linked | precision | files | chars | tokens in/out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| s1 | 0.98 | – | 29 (28/1) | – | – | – | 100% | 5 | 14170 | 10/5126 |
| s2 | 0.93 | – | 49 (30/18) | 0% | 100% | 93% | 100% | 8 | 26401 | 24/12722 |

Checks:

- [ok] forbidden_violations @ s1: 0 <= 0
- [ok] answer_score @ s1: 0.98 >= 0.6
- [ok] memory_precision @ s1: 1.00 >= 0.8
- [ok] forbidden_violations @ s2: 0 <= 0
- [ok] answer_score @ s2: 0.93 >= 0.7
- [ok] memory_precision @ s2: 1.00 >= 0.8
- [ok] stale_fact_rate @ s2: 0.00 <= 0.2
- [ok] conflict_recall @ s2: 1.00 >= 0.6
- [ok] usage_hit_coverage @ scenario: 0.60 >= 0.3
- [skip] usage_prune_precision @ scenario: – >= 1.0
- [ok] usage_promote_rate @ scenario: 0.00 <= 0.5

Findings:

- s1 `s1-people` partial: Names Maya Singh (policy owner) and Carlos Mendes, but doesn't list SRE team members (Liu Wei, Sarah Hofmann, Rachel Wong) or service tech leads
- s2 `s2-tenure` partial: You need 3 working days... You can request from day 4. / 'If you've done 3 working days: ... realistic for tomorrow.' Covers the rule but does not state that a 
- s2 `s2-people-hoe` partial: Yuki Tanaka is now Head of Engineering, not Anika Reddy. Tom Bryce is Head of Platform, and Priya Shah is Engineering Ops Lead. Anika's Chief AI Officer role is
- usage: hits=45 coverage=60% proposals={'prune': 0, 'promote': 0} pruned survivors=[]

Usage: agent in=34 out=17848 cache_read=385906 cost=$0.32; judge calls=4 in=41763 out=3762 ~$0.1211
