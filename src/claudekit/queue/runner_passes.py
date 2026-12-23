"""The runner's suite passes: the CI two-pass recipe, with one deadline across both passes.

Pass 1 runs ``-m "not serial"`` under xdist, pass 2 runs ``-m serial`` alone (the shape
``tests/test_ci_parallel_suite.py`` pins for CI). No import from ``runner_work`` (no cycle);
every dependency arrives in ``PassEnv``.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, List, Optional, Sequence, Tuple

PASS1_SHARE_PCT = 80
NO_TESTS = 5
_SUMMARY = re.compile(r"\bin \d+(\.\d+)?s\b")
_COUNT = re.compile(r"(\d+) (?:passed|failed|skipped|xfailed|xpassed|errors?)")


def build_passes(python: str, targets: Sequence[str], workers: int, single: bool) -> List[List[str]]:
    base = [python, "-m", "pytest", *targets, "-q", "-rfE", "-p", "no:cacheprovider"]
    if single or workers == 0:
        return [base]
    return [base + ["-m", "not serial", "-n", str(workers), "--dist", "loadfile"],
            base + ["-m", "serial"]]


def summary_count(text: str) -> Optional[int]:
    """Tests accounted for on pytest's last summary line (``deselected`` excluded)."""
    last = None
    for line in text.splitlines():
        if _SUMMARY.search(line):
            last = line
    if last is None:
        return None
    return sum(int(n) for n in _COUNT.findall(last))


def read_segment_tail(path: Path, start: int, end: Optional[int], limit: int) -> str:
    """The last ``limit`` bytes of bytes [start, end) of the file (end None = EOF)."""
    try:
        with open(path, "rb") as fh:
            if end is None:
                fh.seek(0, os.SEEK_END)
                end = fh.tell()
            begin = max(start, end - limit)
            fh.seek(begin)
            return fh.read(max(0, end - begin)).decode("utf-8", "replace")
    except OSError:
        return ""


def finalize_exit(codes: Sequence[int], counts: Sequence[Optional[int]], fault_exit: int) -> int:
    """Two-pass exit. An empty pass is fine only if its partner ran tests; a pass that claims
    success or failure without a test is a corrupt gate (fault, which beats every other code)."""
    effective = []
    for i, code in enumerate(codes):
        other = counts[1 - i]
        if code == NO_TESTS:
            code = 0 if other is not None and other >= 1 else NO_TESTS
        elif code in (0, 1) and not counts[i]:
            code = fault_exit
        effective.append(code)
    if fault_exit in effective:
        return fault_exit
    return next((c for c in effective if c != 0), 0)


@dataclass(frozen=True)
class PassEnv:
    start: Callable[[List[str]], Any]
    kill: Callable[[Any], None]
    renew: Callable[[], bool]
    clock: Callable[[], float]
    sleep: Callable[[float], None]
    cancelled: Callable[[], bool]
    budget_s: int
    renew_s: int
    log_path: Path
    fault_exit: int
    note: Callable[[str], None]


@dataclass(frozen=True)
class PassResult:
    exit: int
    stop: Optional[str]
    offsets: Tuple[int, ...]
    codes: Tuple[int, ...] = ()  # raw pytest exit per pass; -1 = killed at the pass-1 cap


def _size(path: Path) -> int:
    try:
        return os.stat(path).st_size
    except OSError:
        return 0


def run_passes(argvs: Sequence[List[str]], env: PassEnv) -> PassResult:
    t0 = last = env.clock()

    def check(proc: Any) -> Optional[str]:
        nonlocal last
        now = env.clock()  # one clock read per check, whatever branch runs
        stop = None
        if env.cancelled():
            stop = "cancel"
        elif now - t0 >= env.budget_s:
            stop = "timeout"
        elif now - last >= env.renew_s:
            if env.renew():
                last = now
            else:
                stop = "lost"
        if stop and proc is not None:
            env.kill(proc)
        return stop

    two = len(argvs) == 2
    cap1 = env.budget_s * PASS1_SHARE_PCT // 100
    codes: List[int] = []
    offsets: List[int] = []
    capped = False
    for i, argv in enumerate(argvs):
        stop = check(None)
        if stop:
            return PassResult(0, stop, tuple(offsets))
        offsets.append(_size(env.log_path))
        proc = env.start(argv)
        while True:
            code = proc.poll()
            if code is not None:
                break
            stop = check(proc)
            if stop:
                return PassResult(0, stop, tuple(offsets))
            if two and i == 0 and env.clock() - t0 >= cap1:
                env.kill(proc)
                capped, code = True, -1
                break
            env.sleep(1)
        codes.append(code)
    raw = tuple(codes)
    if not two:
        return PassResult(codes[0], None, tuple(offsets), raw)
    ends: List[Optional[int]] = list(offsets[1:]) + [None]
    counts = [summary_count(read_segment_tail(env.log_path, offsets[i], ends[i], 65536))
              for i in range(len(codes))]
    if capped:
        codes[0], counts[0] = 1, 1
    result = finalize_exit(codes, counts, env.fault_exit) if two else codes[0]
    if two and result == env.fault_exit:
        env.note("a suite pass ran no tests: exits %s, counts %s" % (codes, counts))
    return PassResult(result, "timeout" if capped else None,
                      tuple(offsets), raw)
