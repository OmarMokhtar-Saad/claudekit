"""`/code-review` runs a deterministic gate (Step 2b) before it spawns the reviewer.

The tests EXTRACT the fenced bash blocks out of the shipped command file and run
them against a scratch project whose `config.json` declares the gate commands, so
the rc and the GATE tokens are executed, not restated. What stays text-only: the
prose rule "do not spawn code-reviewer on GATE RED" (the model's obedience is not
executed here).
"""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
COMMAND = REPO / ".claude" / "commands" / "code-review.md"
HOOK = REPO / ".claude" / "hooks" / "post-implement.sh"
TEXT = COMMAND.read_text(encoding="utf-8")


def _fence_after(heading: str) -> str:
    """The first ```bash fence following `heading` in the command file."""
    idx = TEXT.index(heading)
    m = re.search(r"```bash\n(.*?)\n```", TEXT[idx:], re.S)
    assert m, f"no bash fence after {heading!r}"
    return m.group(1)


GATE_FENCE = _fence_after("### Step 2b")
PARSE_FENCE = _fence_after("### Step 1")


def _project(tmp_path, **cmds):
    hooks = tmp_path / ".claude" / "hooks"
    hooks.mkdir(parents=True)
    shutil.copy(HOOK, hooks / "post-implement.sh")
    project = {"build_cmd": "", "test_cmd": "", "lint_cmd": "", "coverage_cmd": ""}
    project.update(cmds)
    (hooks / "config.json").write_text(json.dumps({"project": project}))
    return tmp_path


def _run(fence, cwd, arguments=""):
    env = dict(os.environ)
    env.pop("ARGS", None)
    env.update(
        ARGUMENTS=arguments,
        ECC_HOOK_PROFILE="standard",
        PYTHONPATH=str(REPO / "src"),
    )
    return subprocess.run(
        ["bash", "-c", fence], cwd=cwd, env=env, capture_output=True, text=True, timeout=120
    )


def test_red_tests_stop_the_review(tmp_path):
    r = _run(GATE_FENCE, _project(tmp_path, test_cmd="false"))
    assert r.returncode == 1
    assert "GATE RED" in r.stdout
    assert "Tests:    FAIL" in r.stdout


def test_red_lint_alone_stops_the_review(tmp_path):
    r = _run(GATE_FENCE, _project(tmp_path, lint_cmd="false"))
    assert r.returncode == 1
    assert "Lint:     FAIL" in r.stdout


def test_green_gate_passes(tmp_path):
    r = _run(GATE_FENCE, _project(tmp_path, build_cmd="true", test_cmd="true", lint_cmd="true"))
    assert r.returncode == 0
    assert "GATE PASS" in r.stdout
    assert "Lint:     PASS" in r.stdout


def test_skip_gate_flag_skips_a_red_gate(tmp_path):
    r = _run(GATE_FENCE, _project(tmp_path, test_cmd="false"), "src --skip-gate")
    assert r.returncode == 0
    assert "GATE SKIPPED" in r.stdout


def test_skip_gate_matches_whole_word_only(tmp_path):
    r = _run(GATE_FENCE, _project(tmp_path, test_cmd="false"), "src --skip-gates")
    assert r.returncode == 1
    assert "GATE RED" in r.stdout


def test_unconfigured_gate_is_announced(tmp_path):
    r = _run(GATE_FENCE, _project(tmp_path))
    assert r.returncode == 0
    assert "Skipping" in r.stdout


def test_flags_never_reach_target(tmp_path):
    r = _run(PARSE_FENCE, tmp_path, "src --skip-gate --severity high")
    assert "Reviewing: src" in r.stdout
    assert "Reviewing: src --" not in r.stdout


def test_skip_gate_lookalike_stays_in_target(tmp_path):
    r = _run(PARSE_FENCE, tmp_path, "src --skip-gates")
    assert "Reviewing: src --skip-gates" in r.stdout


def test_no_gnu_only_escapes_in_the_parse_block():
    assert "\\s" not in PARSE_FENCE and "\\S" not in PARSE_FENCE


def test_gate_precedes_reviewer_and_names_the_runner():
    assert TEXT.index("### Step 2b") < TEXT.index("### Step 3")
    assert "post-implement.sh" in GATE_FENCE
    assert "do not spawn `code-reviewer`" in TEXT
    assert "literal token `GATE PASS` or `GATE SKIPPED`" in TEXT
    assert "CODE REVIEW STOPPED - GATE RED" in TEXT


def test_gate_is_not_a_second_runner():
    for tool in ("pytest", "npm", "ruff"):
        assert tool not in GATE_FENCE


def test_gate_summary_format_is_single():
    assert TEXT.count("pass|skipped|unconfigured") == 2


def test_command_file_stays_within_lint_baseline():
    assert len(TEXT.splitlines()) <= 139


def test_gate_output_file_is_gitignored():
    ignore = (REPO / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert ".claude/reports/last-review-gate.txt" in ignore


@pytest.mark.parametrize("name", ["post-implement.sh"])
def test_hook_runs_lint_before_summary(name):
    src = (REPO / ".claude" / "hooks" / name).read_text(encoding="utf-8")
    assert "run_lint" in src and "lint_ok -eq 1" in src
