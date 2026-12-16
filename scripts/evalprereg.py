"""Eval pre-registration: lock a hypothesis before a run, flag moved goalposts after.

Pure, stdlib-only helpers for scripts/run-evals.py. The only I/O is
read_record/write_record. See evals/prereg/README.md for the record format.
"""
import hashlib
import json
import math
import os
import re
import sys
import time

TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*\Z")
REQUIRED = ("id", "hypothesis", "primary_metric", "direction", "threshold",
            "sample_size", "stop_rule")
OPTIONAL = ("secondary_metrics", "eval_ids", "models", "max_total_cost_usd")

# Sibling module loads fresh on every import, as in run-evals.py: tests load this
# file by path repeatedly.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.modules.pop("evalprereg_eval", None)
from evalprereg_eval import (  # noqa: E402,F401
    DIRECTIONS,
    METRICS,
    _deviation_flags,
    _eval_filter,
    _mean,
    _mean_duration,
    _model_metrics,
    _stats_by_model,
    _verdict,
    _verdict_mismatches,
    definition_warnings,
    diff_spec,
    evaluate_run,
    format_block,
)


def utc_now():
    return time.strftime(TIME_FORMAT, time.gmtime())


MAX_SAMPLE_SIZE = 1000


def _is_number(value):
    """int or finite float (bool excluded); isfinite on floats only: 10**400 overflows it."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return not isinstance(value, float) or math.isfinite(value)


def _reject_constant(name):
    raise ValueError(f"non-finite number {name} is not allowed")


def _finite_float(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError(f"non-finite number {text} is not allowed")
    return value


def load_spec(fh):
    """json.load that refuses NaN, Infinity and overflowing floats such as 1e999."""
    return json.load(fh, parse_constant=_reject_constant, parse_float=_finite_float)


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
        problems.append("threshold: must be a finite number")
    size = spec.get("sample_size")
    if "sample_size" in spec and not (isinstance(size, int) and not isinstance(size, bool)
                                      and 1 <= size <= MAX_SAMPLE_SIZE):
        problems.append(f"sample_size: must be an integer from 1 to {MAX_SAMPLE_SIZE}")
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
        problems.append("max_total_cost_usd: must be a finite number > 0")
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


def read_record(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def write_record(path, record):
    """Exclusive create: an existing record is never overwritten."""
    text = json.dumps(record, indent=2, sort_keys=True, allow_nan=False)
    with open(path, "x", encoding="utf-8") as fh:
        fh.write(text + "\n")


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
