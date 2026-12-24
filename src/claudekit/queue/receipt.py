"""Test receipts: proof that the tests ran on exactly this commit, and the one rule that judges it."""
from __future__ import annotations

import json
import os
import re
import shlex
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional, Tuple

from claudekit.queue import checks
from claudekit.queue.docs_glob import DocsDiff
from claudekit.queue.ship_vcs import Vcs
from claudekit.queue.transport import Run

SCOPES = ("affected", "full", "none")
_PYTEST = re.compile(r"(\d+) (passed|failed)")
_UNITTEST = re.compile(r"Ran (\d+) tests?")
_NODE = re.compile(r"^# tests (\d+)", re.MULTILINE)


@dataclass(frozen=True)
class Receipt:
    sha: str
    scope: str
    cmd: str
    exit: int
    duration_s: float
    tests_ran: int
    rules_sha: str
    at: str


@dataclass(frozen=True)
class Verdict:
    ok: bool
    reason: str


def receipts_dir(common_dir: Path) -> Path:
    return common_dir / "claudekit" / "receipts"


def count_tests(output: str) -> int:
    found = _PYTEST.findall(output)
    if found:
        return sum(int(n) for n, _ in found)
    for pattern in (_UNITTEST, _NODE):
        match = pattern.search(output)
        if match:
            return int(match.group(1))
    return 0


def _write(common_dir: Path, rec: Receipt) -> None:
    folder = receipts_dir(common_dir)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(str(folder), 0o700)
    tmp = folder / f".{rec.sha}.{os.getpid()}.tmp"
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(asdict(rec), fh)
    os.chmod(str(tmp), 0o600)
    os.replace(str(tmp), str(folder / f"{rec.sha}.json"))


def _check_args(vcs: Vcs, scope: str, cmd: str) -> None:
    if scope not in SCOPES:
        raise ValueError(f"scope must be one of {', '.join(SCOPES)}")
    if scope != "none" and not cmd.strip():
        raise ValueError("a test command is required for this scope")
    if vcs.dirty():
        raise ValueError("working tree has uncommitted changes to tracked files")


def _execute(vcs: Vcs, run: Run, clock: Callable[[], datetime], scope: str,
             cmd: str, timeout: float) -> Tuple[int, float, int]:
    if scope == "none":
        return 0, 0.0, 0
    start = clock()
    res = run(shlex.split(cmd), vcs.cwd, timeout, None)
    seconds = round((clock() - start).total_seconds(), 3)
    return res.returncode, seconds, count_tests(res.stdout + "\n" + res.stderr)


def run_receipt(vcs: Vcs, run: Run, clock: Callable[[], datetime], scope: str,
                cmd: str, timeout: float) -> Receipt:
    _check_args(vcs, scope, cmd)
    sha = vcs.head_sha()
    code, seconds, tests = _execute(vcs, run, clock, scope, cmd, timeout)
    rec = Receipt(sha=sha, scope=scope, cmd=cmd, exit=code, duration_s=seconds, tests_ran=tests,
                  rules_sha=vcs.rules_sha(), at=checks.iso_utc(clock()))
    _write(vcs.common_dir(), rec)
    return rec


def load(common_dir: Path, sha: str) -> Optional[Receipt]:
    if not checks.is_sha40(sha):
        return None
    try:
        raw = json.loads((receipts_dir(common_dir) / f"{sha}.json").read_text(encoding="utf-8"))
        strs = [raw[k] for k in ("sha", "scope", "cmd", "rules_sha", "at")]
        code, tests, secs = raw["exit"], raw["tests_ran"], raw["duration_s"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not all(isinstance(s, str) for s in strs) or strs[1] not in SCOPES:
        return None
    if any(isinstance(n, bool) or not isinstance(n, int) for n in (code, tests)):
        return None
    if isinstance(secs, bool) or not isinstance(secs, (int, float)):
        return None
    return Receipt(sha=strs[0], scope=strs[1], cmd=strs[2], exit=code, duration_s=float(secs),
                   tests_ran=tests, rules_sha=strs[3], at=strs[4])


def newest_other(common_dir: Path, head: str) -> Optional[str]:
    best: Optional[Tuple[float, str]] = None
    for path in receipts_dir(common_dir).glob("*.json"):
        if path.stem == head or not checks.is_sha40(path.stem):
            continue
        try:
            stamp = path.stat().st_mtime
        except OSError:
            continue
        if best is None or stamp > best[0]:
            best = (stamp, path.stem)
    return best[1] if best else None


def _judge_docs_only(changed: Optional[DocsDiff]) -> Verdict:
    """Scope `none` ran no tests, so it passes only on a known, non-empty, docs-only diff."""
    if changed is None:
        return Verdict(False, "scope none: cannot list changed files")
    if changed.empty:
        return Verdict(False, "scope none: empty diff")
    if changed.first_non_docs:
        return Verdict(False, f"scope none needs a docs-only diff ({changed.first_non_docs})")
    return Verdict(True, "ok")


def judge(rec: Optional[Receipt], head: str, newest: Optional[str], *,
          changed: Optional[DocsDiff] = None) -> Verdict:
    if rec is None:
        reason = f"no receipt for {head[:7]}"
        if newest:
            reason += f" (newest receipt is for {newest[:7]}: stale)"
        return Verdict(False, reason)
    if rec.sha != head:
        return Verdict(False, "receipt is for another commit")
    if rec.exit != 0:
        return Verdict(False, f"test command failed (exit {rec.exit})")
    if rec.scope in ("affected", "full") and rec.tests_ran <= 0:
        return Verdict(False, "no tests ran")
    if rec.scope == "none":
        return _judge_docs_only(changed)
    return Verdict(True, "ok")
