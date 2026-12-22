#!/usr/bin/env python3
"""Run the CI `checks` job: every check runs, a red or a fault never hides the others.

Exit codes: 0 green; 1 a check failed; 2 usage error or unknown id; 3 environment fault.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Optional, Sequence, TextIO, Tuple

from ci_checks_registry import Check, build_checks
from ci_checks_tools import PinError, Which, preflight

ROOT = Path(__file__).resolve().parent.parent
PREFIX = "checks:"
TIMEOUT_S = 300.0

Run = Callable[[Sequence[str], Path, Dict[str, str], float], Tuple[int, str]]


@dataclass(frozen=True)
class Host:
    """What main() needs from the machine: a process runner, a PATH lookup, an output."""

    run: Run
    which: Which
    out: TextIO


def run_process(
    argv: Sequence[str], cwd: Path, env: Dict[str, str], timeout: float
) -> Tuple[int, str]:
    """Run `argv`, stdout and stderr merged. A file sink: a leftover child cannot hang us."""
    with tempfile.TemporaryFile() as sink:
        note = ""
        try:
            code = subprocess.run(
                list(argv), cwd=str(cwd), env=env, stdin=subprocess.DEVNULL,
                stdout=sink, stderr=subprocess.STDOUT, timeout=timeout,
            ).returncode
        except subprocess.TimeoutExpired:
            code, note = 124, f"\ntimed out after {timeout:g}s"
        sink.seek(0)
        return code, sink.read().decode("utf-8", errors="replace") + note


def _parse(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="ci-checks.py", description="CI `checks` job")
    parser.add_argument("--only", nargs="+", action="extend", metavar="ID")
    parser.add_argument("--preflight", action="store_true", help="only verify the tools")
    parser.add_argument("--list", action="store_true", help="print the check ids")
    parser.add_argument("--timeout", type=float, default=TIMEOUT_S, metavar="SECONDS")
    return parser.parse_args(list(argv))


def _say(out: TextIO, text: str) -> None:
    """Indent tool text so it can never look like one of the script's own lines."""
    for line in text.splitlines():
        out.write(f"  {line}\n")


def _faults(
    checks: Sequence[Check], run: Run, which: Which, root: Path, timeout: float
) -> Dict[str, str]:
    """Selected check id -> why its tool cannot be trusted."""
    needing = [check for check in checks if check.tool]
    if not needing:
        return {}
    try:
        found = preflight(
            root, sys.executable,
            lambda argv: run(argv, root, dict(os.environ), timeout), which,
        )
    except (PinError, OSError, subprocess.SubprocessError) as error:
        return {check.id: " ".join(str(error).split()) for check in needing}
    selected = {check.id for check in needing}
    return {
        fault.check_id: " ".join(fault.message.split())
        for fault in found
        if fault.check_id in selected
    }


def _run_check(check: Check, run: Run, root: Path, timeout: float, out: TextIO) -> bool:
    out.write(f"== {PREFIX}{check.id} ==\n")
    out.flush()
    started = time.monotonic()
    try:
        if check.guard is not None:
            problems = check.guard(root)
            ok, text = not problems, "\n".join(problems)
        else:
            env = {**os.environ, **dict(check.env)}
            code, text = run(check.argv, root, env, timeout)
            ok = code == 0
    except subprocess.TimeoutExpired:
        ok, text = False, f"timed out after {timeout:g}s"
    except Exception as error:  # a crashing check is a red check, never a crash here
        ok, text = False, f"{type(error).__name__}: {error}"
    _say(out, text)
    out.write(f"[{'ok' if ok else 'FAIL'}] {time.monotonic() - started:.1f}s\n")
    out.flush()
    return ok


def main(
    argv: Sequence[str],
    host: Host,
    *,
    checks: Optional[Sequence[Check]] = None,
    root: Optional[Path] = None,
) -> int:
    run, which, out = host.run, host.which, host.out
    try:
        args = _parse(argv)
    except SystemExit as stop:
        return int(stop.code or 0)
    every = tuple(build_checks(sys.executable) if checks is None else checks)
    wanted = [item[len(PREFIX):] if item.startswith(PREFIX) else item for item in args.only or []]
    unknown = sorted(set(wanted) - {check.id for check in every})
    if unknown:
        sys.stderr.write(f"ci-checks: unknown check id: {', '.join(unknown)}\n")
        return 2
    selected = [check for check in every if not wanted or check.id in wanted]
    if args.list:
        out.writelines(f"{PREFIX}{check.id}\n" for check in selected)
        return 0
    base = ROOT if root is None else root
    faults = _faults(selected, run, which, base, args.timeout)
    passed, red = 0, []
    for check in selected:
        if check.id in faults:
            out.write(f"FAULT {PREFIX}{check.id}: {faults[check.id]}\n")
        elif not args.preflight:
            if _run_check(check, run, base, args.timeout, out):
                passed += 1
            else:
                red.append(check.id)
    if not args.preflight:
        out.write(f"checks: {passed} passed, {len(red)} failed, {len(faults)} fault\n")
        out.writelines(f"FAILED {PREFIX}{check_id}\n" for check_id in red)
    if faults:
        return 3
    return 1 if red else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], Host(run_process, shutil.which, sys.stdout)))
