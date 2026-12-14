#!/usr/bin/env python3
"""tri_state_outcome.py - classify a test run as pass / fail / unmeasured.

`classify(exit_code, text)` is the single owner of "did the tests pass". Skips,
no-run, empty suites, unparseable output, timeouts and a non-zero exit with no
failed test are `unmeasured`, never `pass`.

CLI: tri_state_outcome.py [--file P] [--exit-code N] [--require-passed N]
Exit 0 pass / 1 fail / 2 unmeasured. Python 3.9, stdlib only.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from outcome_parsers import Counts, parse_all, strip_ansi  # noqa: E402

TAIL_CHARS = 200_000
LINE_CHARS = 2000
EXIT_CODES = {"pass": 0, "fail": 1, "unmeasured": 2}


def prepare(text: str) -> List[str]:
    return [ln[:LINE_CHARS] for ln in strip_ansi(text[-TAIL_CHARS:]).splitlines()]


def _decide(exit_code: Optional[int], c: Counts, found: bool) -> Tuple[str, List[str]]:
    if c.failed + c.errors > 0:
        return "fail", ["errors>0 (collection or fixture error)" if c.errors else "failed>0"]
    if exit_code is None:
        return "unmeasured", ["no exit code (timeout or spawn failure)"]
    if exit_code < 0:
        return "unmeasured", ["killed by signal %d" % -exit_code]
    if exit_code != 0:
        if c.passed >= 1:
            return "unmeasured", [
                "rc %d with passed %d and no failures: non-test gate failed (coverage "
                "threshold, plugin, teardown crash); check --cov-fail-under in pyproject "
                "addopts, or rerun with --no-cov" % (exit_code, c.passed)
            ]
        why = "no tests ran" if found else "no recognised test summary"
        return "unmeasured", ["rc %d with no passed test: %s" % (exit_code, why)]
    if c.passed >= 1:
        return "pass", []
    if not found:
        return "unmeasured", ["no recognised test summary"]
    return "unmeasured", ["rc 0 but passed == 0 (skipped, zero tests or all ignored)"]


def classify(exit_code: Optional[int], text: str) -> Dict[str, Any]:
    text = strip_ansi(text[-TAIL_CHARS:])
    runner, counts = parse_all(prepare(text))
    c = counts or Counts(0, 0, 0, 0)
    outcome, reasons = _decide(exit_code, c, counts is not None)
    if runner == "go" and "--- PASS:" not in text:
        reasons.append("go: passed counts packages")
    return {
        "outcome": outcome, "passed": c.passed, "failed": c.failed,
        "errors": c.errors, "skipped": c.skipped, "reasons": reasons,
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--file")
    ap.add_argument("--exit-code", type=int, default=None)
    ap.add_argument("--require-passed", type=int, default=None)
    args = ap.parse_args(argv)
    try:
        text = Path(args.file).read_text(errors="replace") if args.file else sys.stdin.read()
    except OSError as err:
        res = classify(None, "")
        res["reasons"] = ["unreadable --file: %s" % err]
        print(json.dumps(res))
        return 2
    res = classify(args.exit_code, text)
    need = args.require_passed
    if res["outcome"] == "pass" and need is not None and res["passed"] < need:
        res["outcome"] = "unmeasured"
        res["reasons"].append("passed %d < required %d" % (res["passed"], need))
    print(json.dumps(res))
    return EXIT_CODES[res["outcome"]]


if __name__ == "__main__":
    sys.exit(main())
