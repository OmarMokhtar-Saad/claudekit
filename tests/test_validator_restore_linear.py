"""The `git restore` check keeps its verdicts and runs in linear time.

Scaling uses a ratio of best-of-5 process times. If it proves flaky on a loaded box, fall back to
an absolute bound at the function level (t(80000) < 1.0 s).
"""
import random
import re
import time

import pytest

from claudekit.security.command_validator import CommandValidator, _git_restore_violation

OLD_RE = re.compile(r'\bgit\b[^;&|]*\brestore\b([^;&|]*)')


def _args_violate(args: str) -> bool:
    return "--staged" not in args or "--worktree" in args or re.search(r'\s-[a-zA-Z]*W', args) is not None


def old_violation(command: str) -> bool:
    """Reference oracle: every git-restore segment is checked (the first-segment-only bug is fixed).

    Old behaviour: only the first git-restore segment was inspected, so a later destructive restore
    was allowed."""
    for segment in re.split(r'[;&|]', command):
        match = OLD_RE.search(segment)
        if match and _args_violate(match.group(1)):
            return True
    return False


PIECES = ["git", "restore", "--staged", "--worktree", "-W", "-SW", "-S", ".", "src/a.py",
          "digit", "gitrestore", "restore-x"]
GLUE = [" ", "\n", ";", "|", "&", "-"]


def random_commands(count: int = 5000):
    rng = random.Random(0)
    for _ in range(count):
        parts = []
        for _ in range(rng.randint(1, 14)):
            parts.append(rng.choice(PIECES))
            parts.append(rng.choice(GLUE))
        yield "".join(parts)


def test_same_verdict_as_old_function():
    violations = restore_not_violation = 0
    for command in random_commands():
        got = _git_restore_violation(command)
        assert got == old_violation(command), repr(command)
        if got:
            violations += 1
        elif "restore" in command:
            restore_not_violation += 1
    assert violations >= 200
    assert restore_not_violation >= 200


@pytest.mark.parametrize("command,expected", [
    ("git restore .", True),
    ("git restore --staged x", False),
    ("git restore --staged --worktree x", True),
    ("git restore -SW x", True),
    ("git -C d restore x", True),
    ("echo git; restore x", False),
    ("git x; git restore .", True),
    ("digit restore .", False),
    ("git restore --staged a restore b", True),
    ("git a\nb restore --staged x", False),
    ("restore x git restore --staged y", False),
    ("git restore --staged x; git restore .", True),
    ("git restore --staged f && git restore g", True),
    ("echo x; git restore --staged a; git restore --staged b", False),
])
def test_pinned_cases(command, expected):
    assert _git_restore_violation(command) is expected
    assert old_violation(command) is expected


def best_time(fn, arg, runs: int = 5) -> float:
    best = float("inf")
    for _ in range(runs):
        start = time.process_time()
        fn(arg)
        elapsed = time.process_time() - start
        best = min(best, elapsed)
        if elapsed > 2.0:
            break
    return best


def test_restore_check_scales_linearly():
    small = best_time(_git_restore_violation, "git push " * 20000)
    big = best_time(_git_restore_violation, "git push " * 80000)
    assert big < 8 * max(small, 0.001)


def test_validate_scales_linearly():
    validator = CommandValidator()
    small = best_time(validator.validate, "git push " * 4000)
    big = best_time(validator.validate, "git push " * 16000)
    assert big < 8 * max(small, 0.001)


@pytest.mark.parametrize("word", ["git ", "restore "])
def test_adversarial_repeats_are_fast(word):
    assert best_time(_git_restore_violation, word * 80000, runs=1) < 1.0
