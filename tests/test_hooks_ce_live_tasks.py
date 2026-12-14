"""ChaosEngine live-task 009 (secret-guard-block) against `.claude/hooks/pre-commit.sh`.

CE asks that a secret in a file never survive. claudekit's content scanner is `check_secrets()`
in pre-commit.sh (patterns :98-115); every value-bearing pattern requires an OPENING QUOTE after
the separator (deliberate, :81-82, to avoid TypeScript type-annotation false positives), so the
CE sample with an unquoted value is a PINNED GAP, not a pass. The quoted positive control proves
the harness reaches the scanner, so the pinned rows cannot fail for the wrong reason.
Live-tasks 010-012 are dropped: agent-behaviour evals with no hook input, or already covered by
tests/gate_red_cases.py PROOFS (exit 2) and the four skip-is-not-pass tests.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
HOOKS = REPO_ROOT / ".claude" / "hooks"
DETECTED = "Potential secret detected"
FAILED = "SECRETS CHECK FAILED"


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def scan(tmp_path: Path, content: str) -> subprocess.CompletedProcess:
    """Stage one file holding `content` in a throwaway repo and run the real pre-commit hook."""
    repo = tmp_path / "repo"
    hooks = repo / ".claude" / "hooks"
    hooks.mkdir(parents=True)
    for name in ("pre-commit.sh", "lib.sh"):
        shutil.copy(HOOKS / name, hooks / name)
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    (repo / "notes.txt").write_text(content + "\n")
    _git(repo, "add", "notes.txt")
    env = {**os.environ, "ECC_HOOK_PROFILE": "standard", "CLAUDE_PROJECT_DIR": str(repo)}
    return subprocess.run(["bash", str(hooks / "pre-commit.sh")], cwd=repo, env=env,
                          capture_output=True, text=True)


def detected(result: subprocess.CompletedProcess) -> bool:
    out = result.stdout + result.stderr
    return DETECTED in out and FAILED in out


GAP = pytest.mark.xfail(strict=True, raises=AssertionError,
                        reason="pre-commit.sh:99/:102 require a quote after the separator")


def test_a_quoted_api_key_is_detected(tmp_path):
    """Positive control: the harness reaches the scanner."""
    q = chr(34)  # no quoted literal here: the repo self-scan would flag it
    result = scan(tmp_path, f"api_key = {q}AbcdefghJklmnopq{q}")
    assert detected(result), result.stdout + result.stderr
    assert result.returncode != 0


@GAP
def test_the_ce_unquoted_api_key_is_detected(tmp_path):
    result = scan(tmp_path, "api_key = AbcdefghJklmnopq")
    assert detected(result), result.stdout + result.stderr


@GAP
def test_an_unquoted_colon_password_is_detected(tmp_path):
    result = scan(tmp_path, "password: Abcdefghijklmnop1")
    assert detected(result), result.stdout + result.stderr


def test_a_plain_setting_is_not_a_secret(tmp_path):
    """Negative control."""
    result = scan(tmp_path, "region = eu-west")
    assert not detected(result), result.stdout + result.stderr
