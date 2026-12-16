"""The default hook log lands beside the hooks, not in the cwd's repo (ce2-new row 4)."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parent.parent / ".claude" / "hooks"


@pytest.fixture
def layout(tmp_path):
    kit = tmp_path / "kit" / ".claude" / "hooks"
    kit.parent.mkdir(parents=True)
    shutil.copytree(HOOKS, kit, ignore=shutil.ignore_patterns("*.log"))
    elsewhere = tmp_path / "elsewhere"
    # The stray directory exists ON PURPOSE: a write into it must succeed, so a
    # regression lands a file instead of failing silently (see test_hook_log_delegation).
    (elsewhere / ".claude" / "hooks").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(elsewhere)], check=True, capture_output=True)
    env = {k: v for k, v in os.environ.items() if k != "LOG_FILE"}
    env.update(CLAUDE_PROJECT_DIR=str(tmp_path / "kit"), ECC_HOOK_PROFILE="standard")
    return kit, elsewhere, env


def _stray(elsewhere):
    return elsewhere / ".claude" / "hooks" / "hooks.log"


def test_hlog_default_lands_beside_lib_sh(layout):
    kit, elsewhere, env = layout
    subprocess.run(["bash", "-c", f'. "{kit}/lib.sh"; HOOK_NAME=t hlog INFO probe'],
                   cwd=elsewhere, env=env, capture_output=True, text=True)
    assert "probe" in (kit / "hooks.log").read_text()
    assert not _stray(elsewhere).exists()


def test_command_guard_logs_beside_the_hook(layout):
    kit, elsewhere, env = layout
    r = subprocess.run(["bash", str(kit / "command-guard.sh")], input="{not json",
                       cwd=elsewhere, env=env, capture_output=True, text=True)
    assert r.returncode == 2, r.stderr
    assert "BLOCK" in (kit / "hooks.log").read_text()
    assert not _stray(elsewhere).exists()


@pytest.mark.parametrize("name", ["file-guard-gate.sh", "injection-scan-gate.sh"])
def test_gates_use_script_dir_log_default(name):
    text = (HOOKS / name).read_text()
    assert 'LOG_FILE="${LOG_FILE:-$SCRIPT_DIR/hooks.log}"' in text
    assert "$ROOT/.claude/hooks/hooks.log" not in text
