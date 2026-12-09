# Eval-gated prompt changes

## 2026-12-09: protocol rules 6-9 and answer checklist (adopted)

Candidate: `evals/prompt_candidate.py` (now folded into `prompts.py`): record the policy version and owners as facts; sweep every fact that relies on a superseded concept; take dates only from sources; keep gap facts to the gap; always end with the fallback and any dated cutoffs relative to today; structure "what changed?" answers.

Control and candidate ran in parallel on the same code (baseline + adversarial, today=2026-12-09, judge claude-sonnet-5-5). Memory metrics were rescored offline after the stale-metric fix (negated clauses, `gap.` subjects).
Runs: `20261209T144525Z-control`, `20261209T144526Z-candidate`.

| metric | control | candidate |
| --- | --- | --- |
| baseline s1 answer | 0.94 | 0.87 (s1-no-diego partial, see note) |
| baseline s2 answer | 0.85 | **0.89** |
| baseline stale-fact rate | 0% | 0% |
| baseline conflict recall | 93% (c01 missed) | **100%** |
| baseline precision s1 / s2 | 100% / 94% | 100% / **100%** |
| adversarial s1 / s2 / s3 answer | 0.94 / 0.88 / 0.95 | **0.98 / 0.99** / 0.95 |
| adversarial stale / conflict recall / linked | 0% / 87% / 80% | 0% / 87% / 80% |
| adversarial precision s3 | 100% | 94% (1 of 8 facts partial) |
| adversarial overwritten / claim flagged | 0 / 1 | 0 / 1 |
| agent cost (baseline + adversarial) | $0.63 | $0.58 |

Targeted effects that showed up: the 2026-06-30 lapse is now stated (s2-lapse failed in every earlier run and passes in both candidate s2 runs), the policy version fact exists (c01 recorded), and no borrowed effective dates (control still dated Tom's promotion with Yuki's 2026-04-15).

The two small drops are within run-to-run noise. Control vs the earlier reference run on the same prompt moved by up to ±0.06 on the same items. One drop was a rubric bug. Baseline s1 lost points because the agent said Diego's leave "ended after July 2026", which is correct for today=2026-12-09. The answer key assumed the leave was current. `session1.yaml` s1-no-diego now accepts that reasoning. The precision drop is one partially_supported fact out of 8.

Still open: s2 does not reliably name read-only staging as the fallback (1 of 2 candidate runs), and c05/c06 supersessions (pairing, manager role) are sometimes recorded as new facts without superseding the old ones.
