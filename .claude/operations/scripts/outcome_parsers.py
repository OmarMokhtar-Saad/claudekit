"""outcome_parsers.py - per-runner test summary parsers (pure, table-driven).

Each parser takes a list of lines and returns Counts(passed, failed, errors, skipped)
or None when that runner's summary is absent. Only summary lines are read; progress
lines such as `FAILED test_x` are never parsed. Python 3.9, stdlib only.
"""

import re
from typing import Callable, List, NamedTuple, Optional, Sequence, Tuple


class Counts(NamedTuple):
    passed: int
    failed: int
    errors: int
    skipped: int


Parser = Callable[[Sequence[str]], Optional[Counts]]

_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)?")
_PYTEST_WORD = (r"(?:passed|failed|errors?|skipped|xfailed|xpassed|deselected|warnings?"
                r"|reruns?|subtests? (?:passed|failed))")
_PYTEST_LINE = re.compile(
    r"^\W*(?:\d+ " + _PYTEST_WORD + r"(?:, )?)+(?: \([^)]*\))? in [\d.]+s")
_SUBTEST_FAILED = re.compile(r"(\d+) subtests? failed\b")
_PYTEST_TOKEN = re.compile(r"(\d+) (passed|failed|errors?|skipped)\b")
_JEST_LINE = re.compile(r"^\s*Tests:?(?!\s*run\b)\s+")
_JEST_SUITES = re.compile(r"^\s*Test (?:Suites|Files):?\s+")
_JEST_TOKEN =re.compile(r"(\d+) (failed|passed|skipped)\b")
_UNITTEST_RAN = re.compile(r"^Ran (\d+) tests? in ")
_UNITTEST_KV = re.compile(r"(failures|errors|skipped|expected failures|unexpected successes)=(\d+)")
_CARGO = re.compile(r"^test result: (?:ok|FAILED)\. (\d+) passed; (\d+) failed; (\d+) ignored")
_GO_PKG = re.compile(r"^(ok|FAIL)(?:\t|\s{2,})\S+")


def strip_ansi(text: str) -> str:
    return _ANSI.sub("", text)


def parse_pytest(lines: Sequence[str]) -> Optional[Counts]:
    for line in reversed(lines):
        if "no tests ran" in line and " in " in line:
            return Counts(0, 0, 0, 0)
        if _PYTEST_LINE.match(line):
            c = {"passed": 0, "failed": 0, "errors": 0, "skipped": 0}
            for n, word in _PYTEST_TOKEN.findall(line):
                c["errors" if word.startswith("error") else word] += int(n)
            c["failed"] += sum(int(n) for n in _SUBTEST_FAILED.findall(line))
            return Counts(c["passed"], c["failed"], c["errors"], c["skipped"])
    return None


def parse_unittest(lines: Sequence[str]) -> Optional[Counts]:
    for i in range(len(lines) - 1, -1, -1):
        m = _UNITTEST_RAN.match(lines[i])
        if not m:
            continue
        total = int(m.group(1))
        res = next((x for x in lines[i + 1:] if x.strip()), "")
        kv = {k: int(v) for k, v in _UNITTEST_KV.findall(res)}
        skipped = kv.get("skipped", 0)
        if res.startswith("OK"):
            return Counts(max(0, total - skipped - kv.get("expected failures", 0)), 0, 0, skipped)
        if res.startswith("FAILED"):
            f = kv.get("failures", 0) + kv.get("unexpected successes", 0)
            e = kv.get("errors", 0)
            return Counts(max(0, total - f - e - skipped), f, e, skipped)
        return None
    if any(x.startswith("NO TESTS RAN") for x in lines):
        return Counts(0, 0, 0, 0)
    return None


def parse_jest(lines: Sequence[str]) -> Optional[Counts]:
    """jest `Tests: 1 failed, 4 passed, 8 total` and vitest `Tests  1 failed | 4 passed (7)`."""
    for line in reversed(lines):
        if _JEST_LINE.match(line):
            c = {"passed": 0, "failed": 0, "skipped": 0}
            for n, word in _JEST_TOKEN.findall(line):
                c[word] += int(n)
            errors = 0 if c["failed"] else _failed_suites(lines)
            return Counts(c["passed"], c["failed"], errors, c["skipped"])
    return None


def _failed_suites(lines: Sequence[str]) -> int:
    """Suites/files that failed to run (syntax error, import crash) while tests passed."""
    for line in reversed(lines):
        if _JEST_SUITES.match(line):
            return sum(int(n) for n, word in _JEST_TOKEN.findall(line) if word == "failed")
    return 0


def parse_go(lines: Sequence[str]) -> Optional[Counts]:
    pkgs_ok = pkgs_fail = v_pass = v_fail = v_skip = 0
    seen = False
    for line in lines:
        s = line.strip()
        v_pass += s.startswith("--- PASS:")
        v_fail += s.startswith("--- FAIL:")
        v_skip += s.startswith("--- SKIP:")
        m = _GO_PKG.match(line)
        if m:
            seen = True
            if m.group(1) == "FAIL":
                pkgs_fail += 1
            elif not line.rstrip().endswith("[no tests to run]"):
                pkgs_ok += 1
        elif line.startswith("?") and "[no test files]" in line:
            seen = True
    if v_pass or v_fail or v_skip:
        return Counts(v_pass, v_fail or pkgs_fail, 0, v_skip)
    return Counts(pkgs_ok, pkgs_fail, 0, 0) if seen else None


def parse_cargo(lines: Sequence[str]) -> Optional[Counts]:
    total = [0, 0, 0]
    found = False
    for line in lines:
        m = _CARGO.match(line)
        if m:
            found = True
            for i in range(3):
                total[i] += int(m.group(i + 1))
    return Counts(total[0], total[1], 0, total[2]) if found else None


PARSERS: Tuple[Tuple[str, Parser], ...] = (
    ("pytest", parse_pytest),
    ("unittest", parse_unittest),
    ("jest", parse_jest),
    ("cargo", parse_cargo),
    ("go", parse_go),
)


def parse_all(lines: List[str]) -> Tuple[Optional[str], Optional[Counts]]:
    """Return (runner, counts) of the first parser whose summary is present."""
    for name, fn in PARSERS:
        counts = fn(lines)
        if counts is not None:
            return name, counts
    return None, None
