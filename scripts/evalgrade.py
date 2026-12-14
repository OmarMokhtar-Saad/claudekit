"""Eval grading: pass@k statistics, check application and oracle validation.

Split out of run-evals.py; behaviour unchanged.
"""
import math
import os
import re
import shutil
import time

from evaldefs import build_workspace
from evalrun import run_agent_status


# ---------------------------------------------------------------------------
# Trials: pass@k / pass^k / flakiness
# ---------------------------------------------------------------------------

def pass_at_k(n, c, k):
    """Unbiased estimator 1 - C(n-c,k)/C(n,k); 1.0 when n-c < k."""
    if n <= 0 or k <= 0:
        return 0.0
    k = min(k, n)
    if n - c < k:
        return 1.0
    return 1.0 - math.comb(n - c, k) / math.comb(n, k)


def pass_pow_k(n, c, k):
    """(c/n)^k: probability that k independent trials all pass."""
    if n <= 0:
        return 0.0
    return (c / n) ** k


def is_flaky(statuses):
    """Mixed outcomes: at least one pass and at least one non-pass."""
    passed = [s == "pass" for s in statuses]
    return any(passed) and not all(passed)


def eval_stats(eid, model, trial_records, k):
    n = len(trial_records)
    c = sum(1 for t in trial_records if t["status"] == "pass")
    return {
        "eval": eid, "model": model, "trials": n, "passes": c, "k": k,
        "pass_at_k": pass_at_k(n, c, k), "pass_pow_k": pass_pow_k(n, c, k),
        "flaky": is_flaky([t["status"] for t in trial_records]),
        "results": [dict({"status": t["status"], "duration_s": t["duration_s"]},
                         **t.get("report", {})) for t in trial_records],
    }


def models_summary(stats):
    grouped = {}
    for st in stats:
        grouped.setdefault(st["model"], []).append(st)
    summary = {}
    for model, items in grouped.items():
        durs = [r["duration_s"] for st in items for r in st["results"]]
        summary[model] = {
            "evals": len(items),
            "flaky_fraction": sum(1 for i in items if i["flaky"]) / len(items),
            "mean_duration_s": sum(durs) / len(durs) if durs else 0.0,
        }
    return summary


def format_model_table(stats):
    rows = ["model | eval | trials | passes | pass@k | pass^k | flaky | mean duration_s"]
    for st in stats:
        durs = [r["duration_s"] for r in st["results"]]
        mean = sum(durs) / len(durs) if durs else 0.0
        rows.append(f"{st['model']} | {st['eval']} | {st['trials']} | {st['passes']} | "
                    f"{st['pass_at_k']:.3f} | {st['pass_pow_k']:.3f} | "
                    f"{'yes' if st['flaky'] else 'no'} | {mean:.1f}")
    return "\n".join(rows)


def run_live_trials(definition, first_ws, trials, model, idle_timeout):
    """Run `trials` live trials. Returns (trial_records, first_payload)."""
    records, first_payload = [], None
    for i in range(trials):
        ws = first_ws if i == 0 else build_workspace(definition)
        t0 = time.monotonic()
        try:
            payload, err, status = run_agent_status(definition, ws, model, idle_timeout)
            failures, cost = [], 0.0
            if err:
                failures = [f"agent run failed: {err}"]
            else:
                if first_payload is None:
                    first_payload = payload
                cost = payload.get("total_cost_usd") or 0.0
                failures = apply_checks(definition, payload.get("result") or "", ws,
                                        payload.get("trajectory"))
                if cost > definition.get("max_cost_usd", 10):
                    failures.append(
                        f"cost {cost:.2f} exceeded budget {definition['max_cost_usd']}")
                status = "fail" if failures else "pass"
        finally:
            if ws is not first_ws:
                shutil.rmtree(ws, ignore_errors=True)
        rec = {"status": status, "failures": failures, "cost": cost,
               "duration_s": round(time.monotonic() - t0, 3)}
        if not err and payload.get("report"):
            rec["report"] = payload["report"]
        records.append(rec)
    return records, first_payload


def apply_checks(definition, result_text, workspace, trajectory=None):
    failures = []
    for check in definition["checks"]:
        ctype, why = check["type"], check.get("why", "")
        if ctype == "regex_present":
            if not re.search(check["pattern"], result_text):
                failures.append(f"regex_present {check['pattern']!r} — {why}")
        elif ctype == "regex_absent":
            if re.search(check["pattern"], result_text):
                failures.append(f"regex_absent {check['pattern']!r} matched — {why}")
        elif ctype in ("tool_called", "tool_not_called", "max_steps"):
            calls = trajectory if trajectory is not None else []
            if ctype == "max_steps":
                if len(calls) > check["limit"]:
                    failures.append(
                        f"max_steps {len(calls)} > limit {check['limit']} — {why}")
            elif ctype == "tool_not_called":
                if any(c["tool"] == check["tool"] for c in calls):
                    failures.append(f"tool_not_called {check['tool']} was called — {why}")
            else:
                wanted = check.get("args_contains") or {}
                if not any(c["tool"] == check["tool"] and all(
                        sub in str(c["args"].get(key, ""))
                        for key, sub in wanted.items()) for c in calls):
                    failures.append(
                        f"tool_called {check['tool']} {wanted or ''} never seen — {why}")
        elif ctype == "workspace_file_contains":
            path = os.path.join(workspace, check["path"])
            if not os.path.isfile(path):
                failures.append(f"missing workspace file {check['path']} — {why}")
            else:
                with open(path, encoding="utf-8") as fh:
                    text = fh.read()
                if not re.search(check["pattern"], text):
                    failures.append(f"{check['path']} lacks {check['pattern']!r} — {why}")
    return failures


def apply_solution(workspace, definition):
    """Overlay `solution_files` (the reference solution) on a built workspace."""
    for rel, content in definition.get("solution_files", {}).items():
        path = os.path.join(workspace, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(content)


def validate_oracle(defs):
    """Prove each definition's checks bind to its reference solution.

    For definitions with `solution_files`: the bare fixture workspace must FAIL
    the checks and the solution overlay must PASS them. Only workspace-state
    checks can be judged without a model, so result-text checks are evaluated
    against an empty result. Returns the list of problem strings (empty = ok).
    """
    problems, checked = [], 0
    for d in defs:
        if not d.get("solution_files"):
            continue
        checked += 1
        base = build_workspace(d)
        sol = build_workspace(d)
        try:
            if not apply_checks(d, "", base):
                problems.append(f"{d['id']}: baseline fixture PASSES the checks "
                                f"(checks do not bind)")
            apply_solution(sol, d)
            failures = apply_checks(d, "", sol)
            if failures:
                problems.append(f"{d['id']}: reference solution FAILS the checks: "
                                f"{failures[0]}")
        finally:
            shutil.rmtree(base, ignore_errors=True)
            shutil.rmtree(sol, ignore_errors=True)
    return problems, checked
