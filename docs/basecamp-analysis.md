# Basecamp-Exercises: what we can reuse

Source: `/Users/francoislorne/Documents/Projects/Training/Basecamp-Exercises` (read-only, HEAD `4062f24`). All paths below are relative to that repo. Notebook code can be dumped with:

```bash
python3 -c "import json,sys;[print(''.join(c['source'])) for c in json.load(open(sys.argv[1]))['cells'] if c['cell_type']=='code']" day2/01_evals/Building_an_Eval.ipynb
```

## 1. Map of the repo

| Path | What it is | Relevance to us |
| --- | --- | --- |
| `basecamp_setup.py` | One-shot setup (uv, venv, kernel, `.env`), `connect()` returns a verified client plus `model`/`fast_model`/`big_model`; `Settings.make_client(timeout, max_retries)` and `Settings.model(name)` handle Anthropic, Bedrock and gateway prefixes | Pattern for a fail-fast credential probe |
| `day1/01_claude-code-workshop` | PDF guide only | None |
| `day1/02_developer-platform/Developer_Platform.ipynb` | Raw Messages API loop: tools, `output_config.format` structured output, adaptive thinking with `output_config.effort`, streaming | Structured-output pattern only. **No Managed Agents, Files API, memory, sessions or context management anywhere in the repo** |
| `day1/03_prompt-rescue/Prompt_Rescue_solo.ipynb` | Prompt-fix exercise with an embedded eval (base64 test cases, JSON validity, priority, entity grounding, LLM judge, iteration log) | Grounding check `_value_in_input`. Its judge is an anti-pattern (see section 3) |
| `day1/04_diagnosing-ai-problems/Diagnose_Fix_Brief.py` (+ `.ipynb`, prompts `system-prompt-*.txt`, tools `*-tools.json`, `runs.jsonl`, `diagnostic-framework.md`) | Multi-agent support system (coordinator + specialists), a **CLI multi-trial eval** with holdout, cost tracking and a JSONL run history | Best template for our CLI harness (item 9) |
| `day2/01_evals/Building_an_Eval.ipynb` (+ `eval_results/*.json`) | Teaching eval harness: task dicts, grader registry, threaded runner, JSON results, LLM-as-judge with structured output | Best template for task schema, grader contract and judge (item 9) |
| `day2/02_inference-optimization/Inference_Optimization.py` (+ `.ipynb`) | Contract extraction pipeline: prompt caching, model routing, schema output, streaming, warm-first parallelism, Batch API, gold-labelled scorecard with accuracy gate and holdout | Caching and context-budget rules (item 6), supersession analog via amendments (items 1/2), scorecard (item 9) |

### Conventions

- `pyproject.toml` with uv, `[tool.uv] package = false`, deps `anthropic[bedrock]>=1.6`, `python-dotenv`. Scripts run with `uv run python <script>.py` from their folder. There are no tests, no pytest, no lint config.
- `AGENTS.md` (imported by `CLAUDE.md`): never print or commit `.env` values, work on main checkout, commit directly on main, collaborate with parallel agents. Per-exercise `CLAUDE.md` (day1/04) forbids editing graders to move the score.
- Model IDs: `claude-sonnet-5` default, `claude-haiku-4-5` fast/judge/probe, `claude-opus-4-8` big, `claude-fable-5` priced. Pricing tables are "cached June 2026". Our `create_agent.py` still uses `claude-sonnet-4-6`.
- Sampling params are not used: "the newest Claude models don't expose sampling parameters like temperature", so signal comes from repeated trials.

## 2. Reuse for our items

### Item 9: multi-session eval harness with metrics

Take the shape from `day2/01_evals` and the CLI/history from `day1/04`.

- **Task schema** (`Building_an_Eval.ipynb` cell 14): `{"id", "description", "query", "category", "graders": [{"type": ..., "checks": [...]}]}`. A task passes only if every check of every grader scores 1.0. For us a task becomes a *scenario*: an ordered list of sessions (docs to upload + question), plus graders per session and graders on the memory store after each session. Store as JSONL, which the notebook itself names as the production format.
- **Grader contract** (cell 9): `grade_x(result, check, context) -> {"score": 0.0|1.0, "reason": str}`, dispatched through `GRADER_REGISTRY`. Deterministic graders to copy: `grade_response_contains`, `grade_response_numeric`, `grade_tool_use` (partial, case-insensitive argument match). Add our own: `memory_file_contains`, `memory_fact_current` (fact X has value Y and is not superseded), `no_stale_fact` (answer does not assert a superseded value).
- **Runner** (cell 10): `parse_transcript(messages)` owns extraction, `run_single_task(agent_fn, task, model)` catches agent exceptions into an `error` field (a failed run is not a failed task), each grader call is wrapped in try/except, metrics per task are `time, tool_calls, turns, input_tokens, output_tokens`. `run_eval(...)` returns data and never prints. `print_summary` gives overall and per-category pass rate. `save_results` writes `eval_results/eval_{model}_{YYYYmmdd_HHMMSS}.json` with `{"runs": [[task_result]], "config": {...}}`.
- **LLM judge** (cell 23): `JUDGE_SCHEMA` with `verdict` enum `PASS|FAIL` and a one-sentence `reason`, passed as `output_config={"format": JUDGE_SCHEMA}` on `claude-haiku-4-5`, `max_tokens=512`. User prompt is `<query>…</query> <response>…</response> <criterion>…</criterion> Does the response satisfy the criterion?`. System prompt: judge only the given criterion; equivalent wording passes; empty, refusal or off-question is FAIL; quote the deciding part. Empty response short-circuits to FAIL. One atomic criterion per call. Negative criteria ("Response does not claim X") are first-class, which is exactly what we need for "does not cite the 2-week tenure rule after round 2". The rubric in `docs/session1-answer-key.md` maps directly onto atomic judge criteria.
- **Multi-trial CLI** (`Diagnose_Fix_Brief.py` L771-967): one thread pool over `(task, trial)` jobs with `--concurrency`, `--trials`, `--model`, `--holdout`, `--ticket` (one run, print summary), `--capture` (write reference traces). Tasks have `graders` and a `resolution` subset: the headline rate counts only the resolution graders, and honesty graders (`no_overclaim`, `no_false_resolution`) are extra signal. `print_scoreboard` shows per-grader `3/5 ###..` bars, the routing distribution per task, the headline rate and cost per trial. `record_run` appends a summary row to `runs.jsonl`; `print_history` shows the last 8 runs and the delta against the last run of the same task set.
- **Cost**: `cost_of(usage, model)` (Diagnose_Fix_Brief.py L577) and `calculate_cost` (Inference_Optimization.py L225) price input, output, cache read at 0.10x and cache write at 1.25x. `_usage_add` accumulates all four usage counters across turns.
- **Structured gold + gate** (Inference_Optimization.py L377, L523, L1059): `GOLD` dict per item, `grade_fields` does per-field checks, accuracy below 0.90 zeroes the composite score. Good shape for grading a memory snapshot field by field.
- **Holdout**: both day1/04 (`HOLDOUT_TASKS`) and day2/02 (`HOLDOUT_CONTRACTS`) keep unseen cases to catch overfitted prompt fixes. We should hold out one contradiction scenario.

### Items 1 and 2: provenance, effective dates, supersession

There is no memory code in the repo, but the contract pipeline encodes the same rule we need:

- Playbook text (Inference_Optimization.py L412, L438): "Amendments override the original clause — always check for amendments before reporting." L463: "If two clauses conflict and no amendment resolves them, report the more conservative reading and say so in evidence." This is a ready-made policy for our agent: a later effective doc supersedes; an unresolved conflict keeps both and answers conservatively, saying so.
- Gold items C-104/C-105 (cap deleted by an amendment, expected `null`) are the minimal test shape: original fact + later amendment gives an expected current value.
- `EXTRACTION_SCHEMA` (L814) requires an `evidence` field citing section numbers and uses nullable typed fields with `additionalProperties: false`. Reuse it to make fact writes schema-constrained (`subject, predicate, value, source_doc, source_section, effective_from, valid_until, superseded_by, recorded_at`) so the eval can parse the store.
- `_value_in_input(value, input_text)` (Prompt_Rescue_solo.ipynb) checks a value is derivable from its source text, with normalisation, numeric and approximate fallbacks. Reuse as a provenance grader: every stored fact value must appear in its cited doc.

### Item 5: scoped stores org/tenant/user

Nothing in Basecamp. The only related hint is the caching rule below: shared org content must sit in a stable prefix and tenant or user content after it, or tenants invalidate each other's cache.

### Item 6: Files API, retrieval, context budget

No Files API usage in Basecamp. What transfers (Inference_Optimization.py):

- Caching is a prefix match over tools, then system, then messages; any byte change invalidates everything after it. Mark the stable block with `cache_control: {"type": "ephemeral"}` and put volatile content (date, session id, new docs, per-tenant memory) after it. Minimum cacheable prefix: 4096 tokens on Opus/Haiku, 2048 on Sonnet; shorter silently does not cache. Verify with `usage.cache_read_input_tokens`.
- Warm the cache with one request before fanning out (`run_portfolio(..., warm_first=True)`), since an entry is only readable once the first response starts streaming. Relevant when the eval runs trials in parallel.
- Collapse round trips: chained calls re-bill earlier output as input. Track input tokens per session as the context-budget metric and report it in the eval alongside cost.

## 3. Gaps and pitfalls

- **No stateful evals.** Every Basecamp trial is independent. We need a fresh memory store per trial (or snapshot and restore), sequential sessions inside a trial, and graders that read store state between sessions. Concurrency must be across trials, never across sessions of the same trial.
- **Grade state, not narrative.** Meridian's graders check tool-call arguments and side effects (right refund amount on the right transaction) so the agent cannot pass by saying the right words. Our equivalent: check what is in `/mnt/memory` and which facts are marked superseded, not just the answer text. `docs/session1-grade.md` already found the store overwritten in place by a later run, which a per-trial store would prevent.
- **Judge failing open.** `judge_response` in Prompt_Rescue_solo.ipynb returns PASS on ambiguous output and on API exceptions. Judge errors must score 0 or mark the run as errored.
- **Judge calibration** is not covered. Spot-check judge verdicts against `docs/session1-grade.md` before trusting rates.
- **Statistics are thin.** Pass@k, pass^k and confidence intervals appear only as extension ideas in `day2/01_evals`. Report at least pass rate over N trials and pass^k for the supersession check, since a flaky "remembers the update" is a failure for production.
- **Brittle string graders.** The notebook replaces `response_contains "don't"` with judge criteria for that reason. Use string checks only for exact facts (`#sre-access-requests`, `3 days`) and judges for framing.
- **Retries.** Prefer the SDK's built-in backoff (`max_retries=8`, as in Meridian) over hand-rolled loops. Each Managed Agents session is many calls, so keep default concurrency low.
- **Tooling mismatch.** Basecamp uses uv + `pyproject.toml`; we use `requirements.txt` with `anthropic>=0.116.0` (for the `agent-memory-2026-07-22` beta header). Basecamp floors `anthropic[bedrock]>=1.6`, a newer major. If we move to uv or bump the SDK, re-check that `client.beta.memory_stores` and `client.beta.sessions` behave the same.
