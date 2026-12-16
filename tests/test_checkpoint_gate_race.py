"""checkpoint-gate: a same-second checkpoint tag is not a failure (ce2-new row 3)."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parent.parent / ".claude" / "hooks"
EPOCH = "1900000000"
TAG = "ck-checkpoint/" + EPOCH
REAL_GIT = shutil.which("git")
REAL_DATE = shutil.which("date")

DATE_SHIM = f'#!/bin/bash\n[ "$1" = "+%s" ] && {{ echo {EPOCH}; exit 0; }}\nexec {REAL_DATE} "$@"\n'
# tag -a always fails and creates nothing: a real tag failure.
GIT_FAIL_SHIM = (f'#!/bin/bash\ncase " $* " in *" tag -a "*) exit 1 ;; esac\n'
                 f'exec {REAL_GIT} "$@"\n')
# tag -a fails now; the same tag appears ~0.2 s later (a winner holding the ref lock).
GIT_LATE_SHIM = (
    '#!/bin/bash\n'
    'case " $* " in *" tag -a "*)\n'
    '  name="${@: -2:1}"; snap="${@: -1}"; root="$2"\n'
    f'  ( sleep 0.2; {REAL_GIT} -C "$root" tag -a -m late "$name" "$snap" ) >/dev/null 2>&1 &\n'
    '  exit 1 ;;\n'
    'esac\n'
    f'exec {REAL_GIT} "$@"\n')


def _git(repo, *args):
    subprocess.run([REAL_GIT, "-C", str(repo), *args], check=True, capture_output=True,
                   env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                            GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t"))


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    (root / ".claude" / "plans").mkdir(parents=True)
    (root / "src").mkdir()
    (root / "src" / "a.py").write_text("x = 1\n")
    shutil.copytree(HOOKS, root / ".claude" / "hooks", ignore=shutil.ignore_patterns("*.log"))
    _git(root, "init", "-q")
    # The hook runs git stash create / tag -a itself: it needs an identity, which a CI
    # runner (no global git config, no hostname fallback) does not have.
    _git(root, "config", "user.name", "t")
    _git(root, "config", "user.email", "t@t")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "init")
    (root / "src" / "a.py").write_text("x = 2\n")  # tracked and modified
    return root


def _shim(tmp_path, name, body):
    d = tmp_path / ("shim-" + name)
    d.mkdir()
    (d / name).write_text(body)
    (d / name).chmod(0o755)
    return d


def _env(repo, *shims):
    path = os.pathsep.join([str(s) for s in shims] + [os.environ["PATH"]])
    return dict(os.environ, PATH=path, CLAUDE_PROJECT_DIR=str(repo),
                CK_CHECKPOINT_FRESH_SECONDS="0", ECC_HOOK_PROFILE="standard")


def _log(repo):
    return (repo / ".claude" / "hooks" / "hooks.log").read_text()


def _payload(repo):
    return json.dumps({"tool_name": "Edit",
                       "tool_input": {"file_path": str(repo / "src" / "a.py")}})


def _start(repo, env):
    return subprocess.Popen(["bash", str(repo / ".claude" / "hooks" / "checkpoint-gate.sh")],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, cwd=repo, env=env)


def _run(repo, env):
    p = _start(repo, env)
    _, err = p.communicate(_payload(repo), timeout=60)
    return p.returncode, err


def _tags(repo):
    r = subprocess.run([REAL_GIT, "-C", str(repo), "tag", "-l", "ck-checkpoint/*"],
                       capture_output=True, text=True)
    return r.stdout.split()


def test_second_run_in_the_same_second_is_allowed(repo, tmp_path):
    env = _env(repo, _shim(tmp_path, "date", DATE_SHIM))
    assert _run(repo, env) == (0, "")
    assert _tags(repo) == [TAG]
    rc, err = _run(repo, env)
    assert (rc, err) == (0, "")
    assert _tags(repo) == [TAG]
    assert "already created by a concurrent run" in _log(repo)


def test_four_parallel_runs_all_pass(repo, tmp_path):
    env = _env(repo, _shim(tmp_path, "date", DATE_SHIM))
    procs = [_start(repo, env) for _ in range(4)]
    results = [(p.communicate(_payload(repo), timeout=60), p.returncode) for p in procs]
    assert [rc for _, rc in results] == [0, 0, 0, 0], results
    assert _tags(repo) == [TAG]


def test_winner_still_holding_the_lock_is_polled_for(repo, tmp_path):
    shims = [_shim(tmp_path, "date", DATE_SHIM), _shim(tmp_path, "git", GIT_LATE_SHIM)]
    rc, err = _run(repo, _env(repo, *shims))
    assert (rc, err) == (0, "")
    assert "already created by a concurrent run" in _log(repo)


def test_a_real_tag_failure_still_blocks(repo, tmp_path):
    shims = [_shim(tmp_path, "date", DATE_SHIM), _shim(tmp_path, "git", GIT_FAIL_SHIM)]
    rc, err = _run(repo, _env(repo, *shims))
    assert rc == 2
    assert "could not tag the checkpoint" in err
    assert _tags(repo) == []
