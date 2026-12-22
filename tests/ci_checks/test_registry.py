"""The registry is the CI `checks` job's step list: nothing may drop out of it."""

from __future__ import annotations

import re

import pytest

from ci_checks.helpers.loader import SCRIPTS, load_script

ROOT = SCRIPTS.parent

CI_CHECK_IDS = [
    "ruff",
    "codex-mirror",
    "mypy",
    "docs-counts",
    "model-policy",
    "context-floor",
    "rule-owners",
    "plan-index",
    "prompt-lint",
    "settings-hooks",
    "shellcheck-install",
    "shellcheck-hooks",
    "no-skip-permissions",
    "ops-scripts",
    "install-help",
    "registry",
    "kit-history",
    "action-pins",
    "mcp-pins",
    "changelog",
]


@pytest.fixture
def checks(monkeypatch):
    return load_script(monkeypatch, "ci_checks_registry").build_checks("PY")


def by_id(checks):
    return {check.id: check for check in checks}


def test_registry_ids_are_the_ci_checks_job_list(checks):
    assert [check.id for check in checks] == CI_CHECK_IDS


def test_ids_match_the_runner_grammar(checks):
    assert all(re.fullmatch(r"[a-z][a-z0-9-]{0,39}", check.id) for check in checks)


def test_ids_are_unique(checks):
    assert len(by_id(checks)) == len(checks)


def test_every_script_path_in_the_registry_exists(checks):
    paths = [arg for check in checks for arg in check.argv if arg.endswith((".py", ".sh"))]
    assert paths
    assert [path for path in paths if not (ROOT / path).is_file()] == []


def test_mypy_argv_is_the_pinned_deterministic_form(checks):
    assert by_id(checks)["mypy"].argv == ("PY", "-m", "mypy", "--no-site-packages")


def test_prompt_lint_carries_pythonpath_src(checks):
    assert by_id(checks)["prompt-lint"].env == (("PYTHONPATH", "src"),)


def test_each_check_is_argv_xor_guard(checks):
    for check in checks:
        assert check.kind in ("argv", "guard"), check.id
        assert bool(check.argv) == (check.kind == "argv"), check.id
        assert (check.guard is not None) == (check.kind == "guard"), check.id


def test_tool_checks_are_exactly_ruff_mypy_and_the_two_shellchecks(checks):
    tools = {check.id: check.tool for check in checks if check.tool is not None}
    assert tools == {
        "ruff": "ruff",
        "mypy": "mypy",
        "shellcheck-install": "shellcheck",
        "shellcheck-hooks": "shellcheck",
    }
