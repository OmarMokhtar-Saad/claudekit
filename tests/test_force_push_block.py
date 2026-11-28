"""B2: block-no-verify.sh denies forced pushes to protected targets."""
import json
import os
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HOOK = REPO / ".claude" / "hooks" / "block-no-verify.sh"


def run(command, profile="standard"):
    payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})
    env = dict(os.environ, ECC_HOOK_PROFILE=profile)
    return subprocess.run(
        ["bash", str(HOOK)], input=payload, capture_output=True, text=True,
        cwd=str(REPO), env=env, timeout=30,
    )


def test_force_push_main_denied_standard():
    r = run("git push --force origin main")
    assert r.returncode == 2
    assert "BLOCKED" in r.stderr


def test_short_f_denied():
    assert run("git push -f origin master").returncode == 2


def test_plus_refspec_denied():
    assert run("git push origin +main").returncode == 2


def test_force_with_lease_allowed():
    r = run("git push --force-with-lease origin main")
    assert r.returncode == 0
    assert "BLOCKED" not in r.stderr


def test_feature_branch_force_warns_not_denies():
    r = run("git push --force origin feature/x")
    assert r.returncode == 0
    assert "WARNING" in r.stdout


def test_bare_force_no_refspec_denied():
    assert run("git push --force").returncode == 2
    assert run("git push -f origin").returncode == 2


def test_chained_segment_denied():
    assert run("echo x && git push -f origin main").returncode == 2


def test_quoted_mention_not_flagged():
    r = run('echo "git push --force origin main"')
    assert r.returncode == 0
    assert r.stdout == ""


def test_minimal_profile_exits_0():
    assert run("git push --force origin main", profile="minimal").returncode == 0


def test_strict_profile_denied():
    assert run("git push -f origin main", profile="strict").returncode == 2
