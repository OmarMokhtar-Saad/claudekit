"""Pre-registration CLI glue: flag parsing, lock, verify and preflight.

Split out of run-evals.py; behaviour unchanged.
"""
import json
import os
import sys

import evalprereg
from evalcassette import fingerprint
from evaldefs import PREREG_DIR


def _flag_value(argv, name, cast, default):
    """Value following `name` in argv, cast; ValueError names the flag."""
    if name not in argv:
        return default
    idx = argv.index(name)
    if idx + 1 >= len(argv):
        raise ValueError(f"{name} needs a value")
    try:
        return cast(argv[idx + 1])
    except ValueError:
        raise ValueError(f"{name} {argv[idx + 1]!r}") from None


PREREG_UNSUPPORTED = ("--replay", "--inject", "--dry-run", "--list", "--validate-oracle")


def _eprint(msg):
    print(msg, file=sys.stderr)


def _digests(defs, only_ids=None):
    return {d["id"]: evalprereg.eval_digest(fingerprint(d), d) for d in defs
            if only_ids is None or d["id"] in only_ids}


def _prereg_lock(argv, defs):
    if "--only" in argv:
        _eprint("--only cannot be combined with --prereg-lock (a record locks the full "
                "eval set; list a subset in the spec's `eval_ids`)")
        return 2
    try:
        spec_path = _flag_value(argv, "--prereg-lock", str, None)
        with open(spec_path, encoding="utf-8") as fh:
            spec = evalprereg.load_spec(fh)
    except (ValueError, OSError) as exc:
        _eprint(f"prereg spec unreadable: {exc}")
        return 2
    problems = evalprereg.validate_spec(spec, [d["id"] for d in defs])
    if problems:
        for prob in problems:
            _eprint(f"prereg spec: {prob}")
        return 2
    scope = spec.get("eval_ids") or [d["id"] for d in defs]
    record = evalprereg.build_record(spec, _digests(defs, set(scope)), evalprereg.utc_now())
    path = os.path.join(PREREG_DIR, spec["id"] + ".json")
    try:
        os.makedirs(PREREG_DIR, exist_ok=True)
        evalprereg.write_record(path, record)
    except FileExistsError:
        _eprint(f"prereg record already exists: {path} (records are never overwritten)")
        return 2
    print(f"locked {path} {record['spec_hash']}")
    return 0


def _inside(path, directory):
    real, base = os.path.realpath(path), os.path.realpath(directory)
    return os.path.commonpath([real, base]) == base


def _record_ref(path):
    rel = os.path.relpath(path, PREREG_DIR)
    return path if rel.startswith("..") else rel.replace(os.sep, "/")


def _prereg_verify(argv):
    try:
        with open(_flag_value(argv, "--prereg-verify", str, None), encoding="utf-8") as fh:
            report = json.load(fh)
        rec_path = _flag_value(argv, "--prereg", str, None) or os.path.join(
            PREREG_DIR, report["prereg"]["record_path"])
        if not _inside(rec_path, PREREG_DIR):
            _eprint("record_path outside PREREG_DIR")
            return 2
        record = evalprereg.read_record(rec_path)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        _eprint(f"prereg verify: cannot load report or record: {exc!r}")
        return 2
    flags = evalprereg.verify_report(report, record, evalprereg.utc_now())
    for flag in flags:
        print(f"FLAG {flag}")
    print(f"{len(flags)} integrity flag(s)")
    return 3 if flags else 0


def _prereg_standalone(argv, defs):
    if "--prereg-lock" in argv and "--prereg-verify" in argv:
        _eprint("--prereg-lock and --prereg-verify cannot be combined")
        return 2
    return _prereg_lock(argv, defs) if "--prereg-lock" in argv else _prereg_verify(argv)


def _prereg_preflight(argv, defs):
    """Load + check the record before any spend. Returns (record, path, exit_code)."""
    try:
        path = os.path.abspath(_flag_value(argv, "--prereg", str, None))
        record = evalprereg.read_record(path)
    except (ValueError, OSError, TypeError) as exc:
        _eprint(f"prereg record unreadable: {exc}")
        return None, None, 2
    problems = evalprereg.check_record(record, evalprereg.utc_now())
    if problems:
        for prob in problems:
            _eprint(prob)
        return None, None, 2
    for warn in evalprereg.definition_warnings(record, _digests(defs)):
        _eprint(f"warning: {warn}")
    return record, path, 0
