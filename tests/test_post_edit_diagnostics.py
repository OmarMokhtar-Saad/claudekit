"""Behavioural tests for .claude/hooks/post-edit-diagnostics.py (run as a subprocess)."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / ".claude" / "hooks" / "post-edit-diagnostics.py"
needs_ruff = pytest.mark.skipif(shutil.which("ruff") is None, reason="ruff not installed")


def run(file_path, profile="standard", path_env=None, tool="Edit"):
    env = dict(os.environ, ECC_HOOK_PROFILE=profile)
    if path_env is not None:
        env["PATH"] = path_env
    data = {"tool_name": tool, "tool_input": {"file_path": str(file_path)}}
    return subprocess.run([sys.executable, str(HOOK)], input=json.dumps(data),
                          capture_output=True, text=True, env=env, timeout=30)


def context(proc):
    assert proc.returncode == 0, proc.stderr
    if not proc.stdout.strip():
        return None
    out = json.loads(proc.stdout)["hookSpecificOutput"]
    assert out["hookEventName"] == "PostToolUse"
    return out["additionalContext"]


@needs_ruff
def test_lint_error_in_additional_context(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("import os\n")
    ctx = context(run(f))
    assert ctx is not None and "F401" in ctx


@needs_ruff
def test_clean_file_silent(tmp_path):
    f = tmp_path / "ok.py"
    f.write_text("x = 1\n")
    assert context(run(f)) is None


def test_ruff_missing_silent_exit0(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("import os\n")
    empty = tmp_path / "empty"
    empty.mkdir()
    proc = run(f, path_env=str(empty))
    assert proc.returncode == 0 and proc.stdout == ""


def test_minimal_profile_silent(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("import os\n")
    assert run(f, profile="minimal").stdout == ""


@needs_ruff
def test_output_bounded_2000(tmp_path):
    f = tmp_path / "many.py"
    f.write_text("".join("import mod%d\n" % i for i in range(400)))
    ctx = context(run(f))
    assert ctx is not None and len(ctx) <= 2000


def test_non_py_ignored(tmp_path):
    f = tmp_path / "notes.txt"
    f.write_text("import os\n")
    assert run(f).stdout == ""
