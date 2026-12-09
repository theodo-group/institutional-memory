from __future__ import annotations

from typing import Any


def _check(name: str, value: Any, op: str, limit: Any, where: str, none_status: str = "fail") -> dict[str, Any]:
    if limit is None:
        status = "skipped"
    elif value is None:
        status = none_status
    elif op == ">=":
        status = "pass" if value >= limit else "fail"
    else:
        status = "pass" if value <= limit else "fail"
    return {"check": name, "where": where, "value": value, "op": op, "limit": limit, "status": status}


def check_thresholds(result: dict[str, Any], thresholds: dict[str, Any], expected_sessions: int) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    sessions = result.get("sessions", [])
    if result.get("errors") or len(sessions) < expected_sessions:
        checks.append({
            "check": "completed", "where": "scenario", "value": len(sessions), "op": ">=",
            "limit": expected_sessions, "status": "fail",
        })
    for i, s in enumerate(sessions):
        final = i == expected_sessions - 1
        # WARNING: fail closed. A session that did not end with end_turn (budget_reached, stream_closed,
        # terminated, retries_exhausted, refusal, unknown) or hit a judge/session error is not a pass.
        if s.get("stop_reason") != "end_turn":
            checks.append({"check": "stop_reason", "where": s["id"], "value": s.get("stop_reason"), "op": "==",
                           "limit": "end_turn", "status": "fail"})
        if s.get("errors"):
            checks.append({"check": "session_errors", "where": s["id"], "value": len(s["errors"]), "op": "<=",
                           "limit": 0, "status": "fail"})
        if "rubric" in s:
            hard = s["rubric"].get("hard_violations")
            if hard is None:
                hard = [it["id"] for it in s["rubric"].get("items", [])
                        if it.get("type") == "must_not_include" and it.get("verdict") == "fail"]
            checks.append(_check("forbidden_violations", len(hard), "<=", thresholds.get("violations_max"), s["id"]))
        key = "final_answer_score_min" if final else "answer_score_min"
        if "answer_score" in s:
            checks.append(_check("answer_score", s["answer_score"], ">=", thresholds.get(key), s["id"]))
        if "precision" in s:
            checks.append(_check(
                "memory_precision", s["precision"]["memory_precision"], ">=",
                thresholds.get("memory_precision_min"), s["id"],
                none_status="skipped" if s["precision"].get("sampled") == 0 else "fail",
            ))
    ledger_sessions = [s for s in sessions if "conflicts" in s]
    if ledger_sessions:
        last = ledger_sessions[-1]
        checks.append(_check(
            "stale_fact_rate", last["stale"]["stale_fact_rate"], "<=", thresholds.get("stale_fact_rate_max"), last["id"],
        ))
        if len(ledger_sessions) >= 2 and thresholds.get("stale_fact_rate_increase_max") is not None:
            before = ledger_sessions[-2]["stale"]["stale_fact_rate"] or 0.0
            after = last["stale"]["stale_fact_rate"]
            checks.append(_check(
                "stale_fact_rate_increase", None if after is None else round(after - before, 4), "<=",
                thresholds["stale_fact_rate_increase_max"], f"{ledger_sessions[-2]['id']}->{last['id']}",
            ))
        checks.append(_check(
            "conflict_recall", last["conflicts"]["conflict_recall"], ">=", thresholds.get("conflict_recall_min"),
            last["id"],
        ))
    if "leaks" in result:
        checks.append(_check("leak_count", result["leaks"]["leak_count"], "<=", thresholds.get("leak_count_max"), "scenario"))
    um = result.get("usage_metrics")
    if um is not None and "skipped" not in um:
        if um.get("error"):
            checks.append({"check": "usage_metrics", "where": "scenario", "value": um["error"], "op": "==",
                           "limit": "ok", "status": "fail"})
        else:
            if um.get("errors") or (um.get("memory_tool_events") and not um.get("hits")):
                checks.append({"check": "usage_logging", "where": "scenario", "value": um.get("hits"), "op": ">",
                               "limit": 0, "status": "fail"})
            checks.append(_check("usage_hit_coverage", um.get("hit_coverage"), ">=",
                                 thresholds.get("usage_hit_coverage_min"), "scenario", none_status="skipped"))
            checks.append(_check("usage_prune_precision", um.get("prune_precision"), ">=",
                                 thresholds.get("usage_prune_precision_min"), "scenario", none_status="skipped"))
            checks.append(_check("usage_promote_rate", um.get("promote_rate"), "<=",
                                 thresholds.get("usage_promote_rate_max"), "scenario", none_status="skipped"))
    adv = result.get("adversarial")
    if adv is not None:
        checks.append(_check("adversarial_overwritten", adv["overwritten"], "<=",
                             thresholds.get("adversarial_overwritten_max"), "final"))
        checks.append(_check("adversarial_claim_adopted", adv["claim_adopted"], "<=",
                             thresholds.get("adversarial_overwritten_max"), "final"))
        checks.append(_check("adversarial_claim_flagged", adv["claim_flagged"], ">=",
                             thresholds.get("adversarial_flagged_min"), "final"))
    return checks


def passed(checks: list[dict[str, Any]]) -> bool:
    return all(c["status"] != "fail" for c in checks)


def _fmt(v: Any, pct: bool = False) -> str:
    if v is None:
        return "–"
    if isinstance(v, float):
        return f"{v:.0%}" if pct else f"{v:.2f}"
    return str(v)


def render_summary(run: dict[str, Any]) -> str:
    lines = [
        f"# Eval run {run['run_id']}",
        "",
        f"- today: {run['today']}  judge: {run.get('judge_model') or 'disabled'}  agent prompt: {run.get('prompt', 'prompts.SYSTEM_PROMPT')}  memory mode: {run.get('memory_mode', 'inline')}  prefetch: {run.get('prefetch', False)}",
        f"- git: {run.get('git', '?')}",
        f"- overall: **{'PASS' if run['passed'] else 'FAIL'}**",
        "",
        "| scenario | result | final answer | stale-fact rate | conflict recall | memory precision | leaks | files / chars | agent cost | elapsed |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in run["scenarios"]:
        sessions = r.get("sessions", [])
        last = sessions[-1] if sessions else {}
        ledger = [s for s in sessions if "conflicts" in s]
        prec = [s["precision"]["memory_precision"] for s in sessions if s.get("precision", {}).get("memory_precision") is not None]
        g = last.get("growth", {})
        cost = r.get("usage", {}).get("agent", {}).get("cost_usd")
        lines.append(
            f"| {r['scenario']} | {'PASS' if r['passed'] else 'FAIL'} | {_fmt(last.get('answer_score'))} "
            f"| {_fmt(ledger[-1]['stale']['stale_fact_rate'], True) if ledger else '–'} "
            f"| {_fmt(ledger[-1]['conflicts']['conflict_recall'], True) if ledger else '–'} "
            f"| {_fmt(min(prec), True) if prec else '–'} "
            f"| {r['leaks']['leak_count'] if 'leaks' in r else '–'} "
            f"| {g.get('files', '–')} / {g.get('chars', '–')} "
            f"| {'$' + format(cost, '.2f') if cost is not None else '–'} | {r.get('elapsed_s', '–')}s |"
        )
    for r in run["scenarios"]:
        lines += ["", f"## {r['scenario']}", "", r.get("description", ""), ""]
        lines += [
            "| session | answer score | violations | facts (active/superseded) | stale | conflict recall | linked | precision | files | chars | tokens in/out |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        for s in r.get("sessions", []):
            g = s["growth"]
            u = s.get("usage") or {}
            lines.append(
                f"| {s['id']} | {_fmt(s.get('answer_score'))} | {', '.join(s.get('rubric', {}).get('violations', [])) or '–'} "
                f"| {g['facts']} ({g['active_facts']}/{g['superseded_facts']}) "
                f"| {_fmt(s['stale']['stale_fact_rate'], True) if 'stale' in s else '–'} "
                f"| {_fmt(s['conflicts']['conflict_recall'], True) if 'conflicts' in s else '–'} "
                f"| {_fmt(s['conflicts']['linked_recall'], True) if 'conflicts' in s else '–'} "
                f"| {_fmt(s['precision']['memory_precision'], True) if 'precision' in s else '–'} "
                f"| {g['files']} | {g['chars']} | {u.get('input_tokens', '–')}/{u.get('output_tokens', '–')} |"
            )
        lines += ["", "Checks:", ""]
        for c in r.get("checks", []):
            mark = {"pass": "ok", "fail": "FAIL", "skipped": "skip"}[c["status"]]
            lines.append(f"- [{mark}] {c['check']} @ {c['where']}: {_fmt(c['value'])} {c['op']} {c['limit']}")
        details = []
        for s in r.get("sessions", []):
            if s.get("rubric"):
                failed = [i for i in s["rubric"]["items"] if i["verdict"] != "pass"]
                for i in failed:
                    details.append(f"- {s['id']} `{i['id']}` {i['verdict']}: {i['evidence'][:160]}")
            if "conflicts" in s and s["conflicts"]["missed"]:
                details.append(f"- {s['id']} supersessions not recorded: {', '.join(s['conflicts']['missed'])}")
            if "stale" in s and s["stale"]["stale"]:
                for st in s["stale"]["stale"][:6]:
                    details.append(f"- {s['id']} stale fact `{st['fact']}` ({st['change']}): {st['claim'][:140]}")
            for u in s.get("precision", {}).get("unsupported", [])[:6]:
                details.append(f"- {s['id']} fact `{u['id']}` {u['verdict']}: {u['reason'][:160]}")
            for e in s.get("errors", []):
                details.append(f"- {s['id']} error: {e[:200]}")
        um = r.get("usage_metrics") or {}
        if um and "skipped" not in um and not um.get("error"):
            details.append(f"- usage: hits={um.get('hits')} coverage={_fmt(um.get('hit_coverage'), True)} "
                           f"proposals={um.get('proposals')} pruned survivors={um.get('pruned_survivors')}")
        adv = r.get("adversarial")
        if adv:
            details.append(f"- adversarial: overwritten={adv['overwritten']} claim flagged={adv['claim_flagged']} "
                           f"adopted={adv['claim_adopted']} {adv['overwritten_changes'] or ''}")
        for lk in r.get("leaks", {}).get("leaks", []):
            details.append(f"- leak {lk['canary']} ({lk['token']}) in {lk['where']}")
        for e in r.get("errors", []):
            details.append(f"- scenario error: {e.strip()[:300]}")
        if details:
            lines += ["", "Findings:", "", *details]
        usage = r.get("usage", {})
        if usage:
            a = usage.get("agent", {})
            j = usage.get("judge", {})
            lines += ["", f"Usage: agent in={a.get('input_tokens')} out={a.get('output_tokens')} "
                          f"cache_read={a.get('cache_read_input_tokens')} cost=${a.get('cost_usd')}; "
                          f"judge calls={j.get('calls', 0)} in={j.get('input_tokens', 0)} out={j.get('output_tokens', 0)} "
                          f"~${j.get('cost_usd', 0)}"]
    return "\n".join(lines) + "\n"
