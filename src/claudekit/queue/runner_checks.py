"""The CI ``checks`` pre-pass of the Pro runner: pure helpers plus one budgeted run.

No import from ``runner_work`` (no cycle); ``Outcome`` stays there.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from claudekit.queue.runner_args import is_check_id
from claudekit.queue.runner_passes import PassEnv, run_passes


@dataclass(frozen=True)
class ChecksResult:
    stop: Optional[str]  # None | "cancel" | "timeout" | "lost"
    exit: int  # 0 green, 1 red
    infra: bool  # script exit 2/3 or script missing
    offsets: Tuple[int, ...]


def split_ids(tests: Sequence[str]) -> Tuple[List[str], List[str]]:
    """(pytest ids, check ids), each in input order."""
    pytest_ids = [t for t in tests if not is_check_id(t)]
    check_ids = [t for t in tests if is_check_id(t)]
    return pytest_ids, check_ids


def checks_argv(python: str, script: Path, only: Sequence[str] = ()) -> List[str]:
    argv = [python, str(script)]
    if only:
        argv += ["--only", *only]
    return argv


def remaining_env(env: PassEnv, t0: float) -> Optional[PassEnv]:
    """``env`` with the budget left since ``t0``; None once it is spent."""
    left = int(env.budget_s - (env.clock() - t0))
    if left <= 0:
        return None
    return replace(env, budget_s=left)


def classify_exit(code: int) -> Tuple[int, bool]:
    """(verdict exit, infra fault). Only the script's 0 and 1 are trusted."""
    if code in (0, 1):
        return code, False
    return 1, True


def run_checks(argv: List[str], env: PassEnv, t0: float) -> ChecksResult:
    left = remaining_env(env, t0)
    if left is None:
        return ChecksResult("timeout", 0, False, ())
    res = run_passes([argv], left)
    if res.stop:
        return ChecksResult(res.stop, 0, False, res.offsets)
    code, infra = classify_exit(res.exit)
    return ChecksResult(None, code, infra, res.offsets)


def script_present(worktree: Path, relative: str) -> bool:
    """A regular file at ``relative`` that resolves inside ``worktree``."""
    if Path(relative).is_absolute():
        return False
    try:
        root = worktree.resolve()
        target = (root / relative).resolve()
        target.relative_to(root)
        return target.is_file()
    except (OSError, ValueError, RuntimeError):
        return False
