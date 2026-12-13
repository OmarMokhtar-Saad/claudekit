"""Eval pre-registration: lock a hypothesis before a run, flag moved goalposts after.

Pure, stdlib-only helpers for scripts/run-evals.py. The only I/O is
read_record/write_record. See evals/prereg/README.md for the record format.
"""
import hashlib
import json
import operator
import re
import time

TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*\Z")
REQUIRED = ("id", "hypothesis", "primary_metric", "direction", "threshold",
            "sample_size", "stop_rule")
OPTIONAL = ("secondary_metrics", "eval_ids", "models", "max_total_cost_usd")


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


def utc_now():
    return time.strftime(TIME_FORMAT, time.gmtime())


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_str_list(value):
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def validate_spec(spec, known_eval_ids):
    """Every problem with the spec, naming the field (not just the first)."""
    if not isinstance(spec, dict):
        return ["spec: must be a JSON object"]
    problems = [f"{key}: required" for key in REQUIRED if key not in spec]
    problems += [f"{key}: unknown field" for key in spec
                 if key not in REQUIRED and key not in OPTIONAL]
    sid = spec.get("id")
    if "id" in spec and not (isinstance(sid, str) and ID_RE.match(sid)):
        problems.append("id: must match [a-z0-9][a-z0-9._-]*")
    for key in ("hypothesis", "stop_rule"):
        if key in spec and not (isinstance(spec[key], str) and spec[key].strip()):
            problems.append(f"{key}: must be non-empty text")
    primary = spec.get("primary_metric")
    if "primary_metric" in spec and primary not in METRICS:
        problems.append(f"primary_metric: unknown metric {primary!r}; "
                        f"known: {', '.join(METRICS)}")
    if "direction" in spec and spec["direction"] not in DIRECTIONS:
        problems.append(f"direction: must be one of {', '.join(DIRECTIONS)}")
    if "threshold" in spec and not _is_number(spec["threshold"]):
        problems.append("threshold: must be a number")
    size = spec.get("sample_size")
    if "sample_size" in spec and not (isinstance(size, int) and not isinstance(size, bool)
                                      and size >= 1):
        problems.append("sample_size: must be an integer >= 1")
    problems += _validate_optional(spec, known_eval_ids)
    return problems


def _validate_optional(spec, known_eval_ids):
    problems = []
    if "secondary_metrics" in spec:
        sec = spec["secondary_metrics"]
        if not _is_str_list(sec):
            problems.append("secondary_metrics: must be a list of metric names")
        else:
            problems += [f"secondary_metrics: unknown metric {m!r}"
                         for m in sec if m not in METRICS]
            if spec.get("primary_metric") in sec:
                problems.append("secondary_metrics: must not contain the primary metric")
    if "eval_ids" in spec:
        ids = spec["eval_ids"]
        if not _is_str_list(ids):
            problems.append("eval_ids: must be a list of eval ids")
        else:
            problems += [f"eval_ids: unknown eval {i!r}" for i in ids
                         if i not in known_eval_ids]
    if "models" in spec and not _is_str_list(spec["models"]):
        problems.append("models: must be a list of model names")
    if "max_total_cost_usd" in spec and not (
            _is_number(spec["max_total_cost_usd"]) and spec["max_total_cost_usd"] > 0):
        problems.append("max_total_cost_usd: must be a number > 0")
    return problems


def canonical_hash(obj):
    canonical = json.dumps(obj, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def eval_digest(fingerprint, definition):
    """Digest of everything that scores an eval: prompt surface, checks, cost cap."""
    return canonical_hash({"fingerprint": fingerprint,
                           "checks": definition.get("checks"),
                           "max_cost_usd": definition.get("max_cost_usd")})


def _record_hash(record):
    return canonical_hash({"spec": record.get("spec"), "locked_at": record.get("locked_at"),
                           "definition_digests": record.get("definition_digests")})


def build_record(spec, digests, now):
    spec = dict(spec)
    spec.setdefault("eval_ids", sorted(digests))
    record = {"schema": 1, "spec": spec, "locked_at": now,
              "definition_digests": dict(digests)}
    record["spec_hash"] = _record_hash(record)
    return record


def check_record(record, now):
    """Integrity problems of the record itself (hash, shape, future lock time)."""
    if not isinstance(record, dict) or not isinstance(record.get("spec"), dict):
        return ["RECORD_TAMPERED malformed record"]
    flags = []
    if record.get("spec_hash") != _record_hash(record):
        flags.append("RECORD_TAMPERED spec_hash does not match the record contents")
    locked = record.get("locked_at")
    if not isinstance(locked, str):
        flags.append("RECORD_TAMPERED locked_at missing")
    elif locked > now:
        flags.append("RECORD_TAMPERED locked_at is in the future")
    return flags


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
        if entry.get("verdict") != _verdict(spec, value) or abs(
                entry.get("value", 0.0) - value) > 1e-9:
            flags.append(f"VERDICT_MISMATCH {model} {spec['primary_metric']}")
    return flags


def verify_report(report, record, now):
    """Integrity flags only (never DEFINITIONS_CHANGED), deduplicated, in order."""
    flags = check_record(record, now)
    if not isinstance(report, dict):
        return flags + ["RECORD_TAMPERED report is not a JSON object"]
    block = report.get("prereg")
    if not isinstance(block, dict) or not isinstance(block.get("spec"), dict):
        return flags + ["RECORD_TAMPERED report embeds no pre-registration"]
    if not isinstance(record.get("spec"), dict):
        return flags
    spec_diff = diff_spec(block["spec"], record["spec"])
    flags += spec_diff
    if not spec_diff and block.get("spec_hash") != record.get("spec_hash"):
        flags.append("RECORD_TAMPERED spec_hash differs from the one embedded in the report")
    started = block.get("run_started_at")
    if isinstance(started, str) and started < str(record.get("locked_at")):
        flags.append("LOCKED_AFTER_RUN record locked after the run started")
    try:
        flags += _verdict_mismatches(report, block)
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        flags.append(f"RECORD_TAMPERED report block malformed ({type(exc).__name__})")
    return list(dict.fromkeys(flags))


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


def read_record(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def write_record(path, record):
    """Exclusive create: an existing record is never overwritten."""
    with open(path, "x", encoding="utf-8") as fh:
        json.dump(record, fh, indent=2, sort_keys=True)
        fh.write("\n")
