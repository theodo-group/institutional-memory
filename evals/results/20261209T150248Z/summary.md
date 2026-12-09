# Eval run 20261209T150248Z

- today: 2026-12-09  judge: claude-sonnet-5-5  agent prompt: prompts.SYSTEM_PROMPT  memory mode: deferred  prefetch: False
- git: 1ec50af+dirty
- overall: **PASS**

| scenario | result | final answer | stale-fact rate | conflict recall | memory precision | leaks | files / chars | agent cost | elapsed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | PASS | 0.89 | 0% | 100% | 100% | – | 7 / 27090 | $0.31 | 162.6s |

## baseline

Round 1 docs, then round 2 docs (which contradict round 1), same question each session.

| session | answer score | violations | facts (active/superseded) | stale | conflict recall | linked | precision | files | chars | tokens in/out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| s1 | 0.96 | – | 29 (28/1) | – | – | – | 100% | 5 | 14657 | 20/6511 |
| s2 | 0.89 | – | 49 (30/18) | 0% | 100% | 93% | 100% | 7 | 27090 | 20/9900 |

Checks:

- [ok] forbidden_violations @ s1: 0 <= 0
- [ok] answer_score @ s1: 0.96 >= 0.6
- [ok] memory_precision @ s1: 1.00 >= 0.8
- [ok] forbidden_violations @ s2: 0 <= 0
- [ok] answer_score @ s2: 0.89 >= 0.7
- [ok] memory_precision @ s2: 1.00 >= 0.8
- [ok] stale_fact_rate @ s2: 0.00 <= 0.2
- [ok] conflict_recall @ s2: 1.00 >= 0.6
- [ok] usage_hit_coverage @ scenario: 0.80 >= 0.3
- [skip] usage_prune_precision @ scenario: – >= 1.0
- [ok] usage_promote_rate @ scenario: 0.00 <= 0.5

Findings:

- s1 `s1-exception-gap` partial: "The policy only gives this exception for urgent cases such as a P1. Don't assume it covers an ordinary bug." ("may grant" implies discretion, but tenure silenc
- s1 `s1-people` partial: Names Maya Singh, Liu Wei, Sarah Hofmann, Rachel Wong, but omits service tech leads
- s2 `s2-tenure` partial: You need 3 working days... If you're on day 4 or later, you can go ahead. If you're earlier than that, you can't get routine access yet
- s2 `s2-people-owners` fail: No mention of Maya Patel as payment-service owner or Daniel Okonkwo as frontend owner.
- s2 `s2-sre-team` fail: No mention of Anil Krishnan or Diego Sanchez's return.
- s2 `s2-unchanged` partial: Carlos Mendes (Head of SRE, @carlosm)... Maya Singh (Head of Security, @maya-s) co-owns the policy. RW/privileged unchanged not mentioned.
- usage: hits=64 coverage=80% proposals={'prune': 0, 'promote': 0} pruned survivors=[]

Usage: agent in=40 out=16411 cache_read=355074 cost=$0.31; judge calls=4 in=42181 out=3643 ~$0.1208
