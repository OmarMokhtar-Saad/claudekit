"""run-evals.py flag validation: no run reaches a model (offline)."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
RUNNER = ROOT / "scripts" / "run-evals.py"


def _run_cli(*args, timeout=120):
    env = dict(os.environ, ECC_HOOK_PROFILE="minimal", CK_CLAUDE_BIN="/nonexistent/claude")
    return subprocess.run([sys.executable, str(RUNNER), *args], capture_output=True,
                          text=True, timeout=timeout, env=env)


def test_only_as_last_argument_used_to_raise_IndexError_now_exits_2():
    proc = _run_cli("--dry-run", "--only")
    assert proc.returncode == 2, proc.stderr
    assert "IndexError" not in proc.stderr
    assert "bad flag value" in proc.stderr


def test_inject_as_last_argument_used_to_raise_IndexError_now_exits_2():
    proc = _run_cli("--inject")
    assert proc.returncode == 2, proc.stderr
    assert "IndexError" not in proc.stderr
    assert "bad flag value" in proc.stderr


def test_k_greater_than_trials_was_accepted_with_inconsistent_stats():
    bad = _run_cli("--dry-run", "--trials", "2", "--k", "3")
    assert bad.returncode == 2, bad.stdout
    assert "--k (3) cannot exceed --trials (2)" in bad.stderr
    alone = _run_cli("--dry-run", "--k", "5")
    assert alone.returncode == 2, alone.stdout
    assert _run_cli("--trials", "4", "--k", "2", "--dry-run").returncode == 0


@pytest.mark.parametrize("extra", [["--trials", "2"], ["--k", "1"], ["--json"]])
def test_replay_used_to_ignore_trials_k_and_emit_empty_json(extra):
    proc = _run_cli("--replay", *extra)
    assert proc.returncode == 2, (proc.stdout, proc.stderr)
    assert "--replay serves recorded responses and takes no --trials/--k/--json" in proc.stderr
