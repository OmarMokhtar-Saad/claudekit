"""pre-push.sh integration for the src-without-test advisory (bash hook, no dispatcher)."""

import json
import shutil
import subprocess

import pytest
from src_no_test_helpers import HOOK, RISK, SCRIPT, _env, commit, git, make_clone

ADV = "ADVISORY src-without-test"
PASSED = "Pre-push validation: PASSED"


@pytest.fixture
def repo(tmp_path):
    work = make_clone(tmp_path)
    hooks = work / ".claude" / "hooks"
    scripts = work / ".claude" / "operations" / "scripts"
    hooks.mkdir(parents=True)
    scripts.mkdir(parents=True)
    shutil.copy(str(HOOK), str(hooks / "pre-push.sh"))
    shutil.copy(str(SCRIPT), str(scripts / "src-no-test.py"))
    shutil.copy(str(RISK), str(scripts / "review-risk.py"))
    shutil.copy(str(RISK.with_name("review_risk_input.py")), str(scripts / "review_risk_input.py"))
    commit(work, {}, "add hook files")
    git(work, "push", "-q", "origin", "main")
    git(work, "checkout", "-q", "-b", "feat")
    return work


def _hook(repo):
    return subprocess.run(["bash", ".claude/hooks/pre-push.sh"], cwd=str(repo), env=_env(repo),
                          stdin=subprocess.DEVNULL, capture_output=True, text=True)


def test_hook_prints_advisory(repo):
    commit(repo, {"src/app.py": "x = 1\n"})
    proc = _hook(repo)
    assert proc.returncode == 0
    assert ADV in proc.stdout
    assert proc.stdout.index(ADV) < proc.stdout.index(PASSED)


def test_hook_silent_when_test_added(repo):
    commit(repo, {"src/app.py": "x = 1\n", "tests/test_app.py": "def test_a(): pass\n"})
    proc = _hook(repo)
    assert proc.returncode == 0
    assert "src-without-test" not in proc.stdout
    assert PASSED in proc.stdout


def test_hook_without_script_is_silent(repo):
    (repo / ".claude/operations/scripts/src-no-test.py").unlink()
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "rm script")
    commit(repo, {"src/app.py": "x = 1\n"})
    proc = _hook(repo)
    assert proc.returncode == 0
    assert "src-without-test" not in proc.stdout
    assert "Traceback" not in proc.stdout + proc.stderr
    assert PASSED in proc.stdout


def test_hook_never_blocks_on_crashing_script(repo):
    (repo / ".claude/operations/scripts/src-no-test.py").write_text("raise SystemExit(7)\n")
    commit(repo, {"src/app.py": "x = 1\n"})
    proc = _hook(repo)
    assert proc.returncode == 0
    assert PASSED in proc.stdout


def test_hook_prints_advisory_even_when_suite_fails(repo):
    cfg = repo / ".claude" / "hooks" / "config.json"
    cfg.write_text(json.dumps({"project": {"test_cmd": "false"}}))
    commit(repo, {"src/app.py": "x = 1\n"})
    proc = _hook(repo)
    # rc 1 is the pre-existing blocking behaviour (failing test_cmd), not this change.
    assert proc.returncode == 1
    assert ADV in proc.stdout
