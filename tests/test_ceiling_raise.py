"""Rule cases for scripts/check-ceiling-raise.py: real git repos, real script, no mocks."""

import subprocess
import sys

from ceiling_raise_helpers import (
    BANDIT,
    BUDGET,
    CI,
    FLOOR,
    LINT,
    REPO,
    SCRIPT,
    ci_yml,
    commit,
    floor_py,
    git,
    lint_json,
    make_repo,
    run_gate,
)


def fails(tmp_path, files, needle):
    root, base = make_repo(tmp_path)
    commit(root, files)
    p = run_gate(root, base)
    assert p.returncode == 1, p.stdout
    assert needle in p.stdout, p.stdout


def passes(tmp_path, files):
    root, base = make_repo(tmp_path)
    commit(root, files)
    p = run_gate(root, base)
    assert p.returncode == 0, p.stdout


def test_no_change_passes(tmp_path):
    passes(tmp_path, {"README.md": "x"})


def test_command_lines_raised_fails_naming_file_and_key(tmp_path):
    fails(tmp_path, {LINT: lint_json(lines={"a.md": 120})},
          "FAIL %s command_lines.a.md: 100 -> 120" % LINT)


def test_command_lines_lowered_passes(tmp_path):
    passes(tmp_path, {LINT: lint_json(lines={"a.md": 90})})


def test_new_command_key_passes(tmp_path):
    passes(tmp_path, {LINT: lint_json(lines={"a.md": 100, "b.md": 500})})


def test_new_command_budget_raised_fails(tmp_path):
    fails(tmp_path, {LINT: lint_json(budget=50)}, "new_command_budget")


def test_waiver_added_fails(tmp_path):
    fails(tmp_path, {LINT: lint_json(waivers={"x": "why"})}, "skill_agent_waivers")


def test_budgets_raised_fails_and_payload_is_not_executed(tmp_path):
    marker = tmp_path / "pwned"
    body = "import pathlib\npathlib.Path(%r).write_text('x')\n" % str(marker) + floor_py(2000)
    fails(tmp_path / "r", {FLOOR: body}, "BUDGETS.CLAUDE.md")
    assert not marker.exists()


def test_budget_key_removed_fails(tmp_path):
    fails(tmp_path, {FLOOR: 'BUDGETS = {"skills": 500}\n'}, "BUDGETS.CLAUDE.md")


def test_new_command_budget_constant_raised_fails(tmp_path):
    fails(tmp_path, {BUDGET: "NEW_COMMAND_BUDGET = 60\n"}, "NEW_COMMAND_BUDGET")


def test_cov_floor_lowered_fails_raised_passes(tmp_path):
    fails(tmp_path / "a", {CI: ci_yml(70)}, "cov-fail-under: 85 -> 70")
    passes(tmp_path / "b", {CI: ci_yml(90)})


def test_bandit_baseline_growth_fails(tmp_path):
    fails(tmp_path, {BANDIT: '{"results": [{}]}'}, "results")


def test_ceiling_file_deleted_fails(tmp_path):
    root, base = make_repo(tmp_path)
    git(root, "rm", "-q", LINT)
    git(root, "commit", "-q", "-m", "rm")
    p = run_gate(root, base)
    assert p.returncode == 1 and LINT in p.stdout, p.stdout


def test_unparseable_head_file_fails(tmp_path):
    fails(tmp_path, {LINT: "{not json"}, "unparseable at HEAD")


def test_self_check_passes_on_real_repo():
    p = subprocess.run([sys.executable, str(SCRIPT), "--self-check", "--root", str(REPO)],
                       capture_output=True, text=True, timeout=30)
    assert p.returncode == 0, p.stdout


def test_self_check_fails_on_tree_missing_a_file(tmp_path):
    root, _ = make_repo(tmp_path)
    (root / LINT).unlink()
    p = run_gate(root, "auto", "--self-check")
    assert p.returncode == 1 and LINT in p.stdout, p.stdout
