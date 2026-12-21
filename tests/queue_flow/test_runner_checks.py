"""Unit tests for the runner's checks pre-pass helpers."""
from __future__ import annotations

from pathlib import Path

from claudekit.queue import runner_checks
from claudekit.queue.runner_passes import PassEnv


def _env(now: float, budget: int = 100) -> PassEnv:
    return PassEnv(start=lambda argv: None, kill=lambda proc: None, renew=lambda: True,
                   clock=lambda: now, sleep=lambda s: None, cancelled=lambda: False,
                   budget_s=budget, renew_s=10, log_path=Path("unused"), fault_exit=125,
                   note=lambda text: None)


def test_split_ids_keeps_order_and_separates_kinds():
    mixed = ["checks:ruff", "tests/b.py::t", "checks:mypy", "tests/a.py"]
    assert runner_checks.split_ids(mixed) == (["tests/b.py::t", "tests/a.py"],
                                              ["checks:ruff", "checks:mypy"])


def test_checks_argv_all_and_only():
    script = Path("/w/scripts/ci-checks.py")
    assert runner_checks.checks_argv("py", script) == ["py", str(script)]
    assert runner_checks.checks_argv("py", script, ["checks:ruff", "checks:mypy"]) == [
        "py", str(script), "--only", "checks:ruff", "checks:mypy"]


def test_remaining_env_subtracts_elapsed():
    env = _env(now=130.0)
    left = runner_checks.remaining_env(env, 100.0)
    assert left is not None
    assert left.budget_s == 70
    assert env.budget_s == 100


def test_remaining_env_none_when_spent():
    assert runner_checks.remaining_env(_env(now=200.0), 100.0) is None
    assert runner_checks.remaining_env(_env(now=199.5), 100.0) is None


def test_classify_exit_table():
    table = {0: (0, False), 1: (1, False), 2: (1, True), 3: (1, True), 125: (1, True),
             -9: (1, True)}
    assert {code: runner_checks.classify_exit(code) for code in table} == table


def test_script_present_rejects_a_symlink_escaping_the_worktree(tmp_path):
    tree = tmp_path / "wt"
    (tree / "scripts").mkdir(parents=True)
    (tree / "scripts" / "real.py").write_text("", encoding="utf-8")
    outside = tmp_path / "outside.py"
    outside.write_text("", encoding="utf-8")
    (tree / "scripts" / "link.py").symlink_to(outside)
    assert runner_checks.script_present(tree, "scripts/real.py")
    assert not runner_checks.script_present(tree, "scripts/link.py")
    assert not runner_checks.script_present(tree, "scripts/none.py")
    assert not runner_checks.script_present(tree, str(tree / "scripts" / "real.py"))
    assert not runner_checks.script_present(tree, "")
