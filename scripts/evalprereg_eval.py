"""Eval pre-registration: evaluate a run against its locked record.

Split from evalprereg.py: metrics table, verdicts, deviation flags, report check.
"""
import operator


def _mean(values):
    values = list(values)
    return sum(values) / len(values) if values else 0.0


def _mean_duration(stats, _cost):
    return _mean(r["duration_s"] for st in stats for r in st["results"])


# name -> fn(stats_for_one_model, total_cost) -> float. A new metric is a row.
METRICS = {
    "pass_at_k": lambda stats, _cost: _mean(s["pass_at_k"] for s in stats),
    "pass_pow_k": lambda stats, _cost: _mean(s["pass_pow_k"] for s in stats),
    "pass_rate": lambda stats, _cost: _mean(
        s["passes"] / s["trials"] if s["trials"] else 0.0 for s in stats),
    "flaky_fraction": lambda stats, _cost: _mean(1.0 if s["flaky"] else 0.0 for s in stats),
    "mean_duration_s": _mean_duration,
    "total_cost_usd": lambda _stats, cost: float(cost),
}
DIRECTIONS = {"gte": operator.ge, "gt": operator.gt, "lte": operator.le, "lt": operator.lt}


def _eval_filter(spec):
    """Registered eval ids as a set, or None (all evals) when the spec names none."""
    return set(spec["eval_ids"]) if "eval_ids" in spec else None


def _stats_by_model(stats, eval_ids):
    grouped = {}
    for st in stats:
        if eval_ids is None or st["eval"] in eval_ids:
            grouped.setdefault(st["model"], []).append(st)
    return grouped


def _verdict(spec, value):
    return "CONFIRMED" if DIRECTIONS[spec["direction"]](value, spec["threshold"]) \
        else "NOT_CONFIRMED"


def _model_metrics(spec, stats, total_cost):
    out = {}
    primary = spec["primary_metric"]
    value = METRICS[primary](stats, total_cost)
    out[primary] = {"value": value, "role": "primary", "direction": spec["direction"],
                    "threshold": spec["threshold"], "verdict": _verdict(spec, value)}
    for name in spec.get("secondary_metrics", []):
        out[name] = {"value": METRICS[name](stats, total_cost), "role": "secondary"}
    return out


def definition_warnings(record, digests_now):
    """DEFINITIONS_CHANGED <eval id> for each registered eval whose digest moved."""
    recorded = record.get("definition_digests", {})
    return [f"DEFINITIONS_CHANGED {eid}" for eid in sorted(recorded)
            if eid in digests_now and digests_now[eid] != recorded[eid]]


def _deviation_flags(spec, run, grouped):
    flags = []
    if run["trials"] != spec["sample_size"]:
        flags.append(f"SAMPLE_SIZE_DEVIATION registered {spec['sample_size']} "
                     f"trials, ran {run['trials']}")
    if "models" in spec:
        flags += [f"MODEL_NOT_REGISTERED {m}" for m in sorted(grouped)
                  if m not in spec["models"]]
        flags += [f"MODEL_MISSING {m}" for m in spec["models"] if m not in grouped]
    seen = {st["eval"] for st in run["stats"]}
    flags += [f"EVAL_MISSING {e}" for e in spec.get("eval_ids", []) if e not in seen]
    cap = spec.get("max_total_cost_usd")
    if cap is not None and run["total_cost"] > cap:
        flags.append(f"STOP_RULE_VIOLATED cost {run['total_cost']:.4f} > {cap}")
    return flags


def evaluate_run(record, run):
    """Report block comparing a run (`digests_now, stats, total_cost, trials,
    started_at`) with the record."""
    spec = record["spec"]
    grouped = _stats_by_model(run["stats"], _eval_filter(spec))
    registered = {spec["primary_metric"], *spec.get("secondary_metrics", [])}
    return {
        "id": spec["id"], "spec_hash": record["spec_hash"],
        "locked_at": record["locked_at"], "run_started_at": run["started_at"],
        "spec": spec, "total_cost_usd": run["total_cost"],
        "models": {m: _model_metrics(spec, sts, run["total_cost"])
                   for m, sts in sorted(grouped.items())},
        "exploratory": [n for n in METRICS if n not in registered],
        "flags": _deviation_flags(spec, run, grouped),
        "warnings": definition_warnings(record, run["digests_now"]),
    }


def diff_spec(embedded, current):
    """Fields and metrics that differ between the spec embedded in a report and now."""
    flags = [f"SPEC_CHANGED {key}" for key in sorted(set(embedded) | set(current))
             if embedded.get(key) != current.get(key)]

    def metric_set(spec):
        return set(spec.get("secondary_metrics") or []) | {spec.get("primary_metric")}

    before, after = metric_set(embedded), metric_set(current)
    flags += [f"METRIC_ADDED {m}" for m in sorted(after - before, key=str)]
    flags += [f"METRIC_REMOVED {m}" for m in sorted(before - after, key=str)]
    return flags


def _verdict_mismatches(report, block):
    spec = block["spec"]
    grouped = _stats_by_model(report.get("evals", []), _eval_filter(spec))
    flags = []
    for model, metrics in sorted(block.get("models", {}).items()):
        entry = metrics.get(spec["primary_metric"])
        if entry is None or model not in grouped:
            flags.append(f"VERDICT_MISMATCH {model} primary metric missing")
            continue
        value = METRICS[spec["primary_metric"]](grouped[model],
                                                block.get("total_cost_usd", 0.0))
        if entry.get("verdict") != _verdict(spec, value) or not (
                abs(entry.get("value", 0.0) - value) <= 1e-9):
            flags.append(f"VERDICT_MISMATCH {model} {spec['primary_metric']}")
    return flags


def format_block(block):
    lines = [f"===== PRE-REGISTRATION {block['id']} =====",
             f"locked {block['locked_at']} | run started {block['run_started_at']} | "
             f"{block['spec_hash']}",
             "model | metric | role | value | verdict"]
    for model, metrics in block["models"].items():
        for name, e in metrics.items():
            lines.append(f"{model} | {name} | {e['role']} | {e['value']:.3f} | "
                         f"{e.get('verdict', '-')}")
    if block["exploratory"]:
        lines.append("exploratory (not registered, no verdict): "
                     + ", ".join(block["exploratory"]))
    lines += [f"FLAG {f}" for f in block["flags"]]
    lines += [f"warning: {w}" for w in block["warnings"]]
    if not block["flags"]:
        lines.append("no integrity flags")
    return "\n".join(lines)
