"""checkpoint-gate names a missing git identity as the likely cause of a deny."""
import json
import os
import shutil
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
HOOKS = REPO_ROOT / ".claude" / "hooks"
REAL_GIT = shutil.which("git")
DROP = ("GIT_CONFIG", "GIT_AUTHOR_", "GIT_COMMITTER_", "EMAIL")
# Unborn HEAD makes `rev-parse HEAD` echo "HEAD", so the empty-SNAP deny needs both
# snapshot commands to fail silently.
NO_SNAP_SHIM = ('#!/bin/bash\ncase " $* " in *" stash create "*|*" rev-parse HEAD "*) exit 1 ;; esac\n'
                f'exec {REAL_GIT} "$@"\n')
TAG_FAIL_SHIM = (f'#!/bin/bash\ncase " $* " in *" tag -a "*) exit 1 ;; esac\n'
                 f'exec {REAL_GIT} "$@"\n')


def _git(repo, *args, env=None):
    return subprocess.run([REAL_GIT, "-C", str(repo), *args], capture_output=True,
                          text=True, env=env)


def _make_repo(tmp_path, commit=True, identity=False):
    root = tmp_path / "repo"
    (root / ".claude" / "plans").mkdir(parents=True)
    (root / "src").mkdir()
    (root / "src" / "a.py").write_text("x = 1\n")
    shutil.copytree(HOOKS, root / ".claude" / "hooks", ignore=shutil.ignore_patterns("*.log"))
    _git(root, "init", "-q")
    _git(root, "config", "user.useConfigOnly", "true")
    if identity:
        _git(root, "config", "user.name", "t")
        _git(root, "config", "user.email", "t@t")
    if commit:
        _git(root, "add", "-A")
        r = _git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "init")
        assert r.returncode == 0, r.stderr
        (root / "src" / "a.py").write_text("x = 2\n")
    return root


def _shim(tmp_path, body):
    d = tmp_path / "shim"
    d.mkdir()
    (d / "git").write_text(body)
    (d / "git").chmod(0o755)
    return d


def _env(repo, tmp_path, shim=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith(DROP)}
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    env.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="user.useConfigOnly",
               GIT_CONFIG_VALUE_0="true", GIT_CONFIG_GLOBAL="/dev/null",
               GIT_CONFIG_NOSYSTEM="1", HOME=str(home), XDG_CONFIG_HOME=str(home),
               CLAUDE_PROJECT_DIR=str(repo), CK_CHECKPOINT_FRESH_SECONDS="0",
               ECC_HOOK_PROFILE="standard")
    if shim:
        env["PATH"] = str(shim) + os.pathsep + env["PATH"]
    return env


def _noid_env(repo, tmp_path, shim=None):
    env = _env(repo, tmp_path, shim)
    r = _git(repo, "var", "GIT_COMMITTER_IDENT", env=env)
    assert r.returncode != 0, "git autodetects an identity here; repro is vacuous"
    return env


def _run_gate(repo, env):
    payload = json.dumps({"tool_name": "Edit",
                          "tool_input": {"file_path": str(repo / "src" / "a.py")}})
    p = subprocess.run(["bash", str(repo / ".claude" / "hooks" / "checkpoint-gate.sh")],
                       input=payload, capture_output=True, text=True, cwd=repo, env=env,
                       timeout=60)
    return p.returncode, p.stderr


def _tags(repo):
    return _git(repo, "tag", "-l", "ck-checkpoint/*").stdout.split()


def test_missing_identity_is_named_when_the_tag_fails(tmp_path):
    repo = _make_repo(tmp_path)
    rc, err = _run_gate(repo, _noid_env(repo, tmp_path))
    assert rc == 2, err
    for s in ("could not tag the checkpoint", "Likely cause: no git identity",
              "git config user.name", "git config user.email", "git said:"):
        assert s in err, err
    assert _tags(repo) == []


def test_missing_identity_is_named_when_no_checkpoint_can_be_made(tmp_path):
    repo = _make_repo(tmp_path, commit=False)
    rc, err = _run_gate(repo, _noid_env(repo, tmp_path, _shim(tmp_path, NO_SNAP_SHIM)))
    assert rc == 2, err
    assert "could not create a checkpoint" in err
    assert "user.email" in err


def test_other_tag_failures_keep_their_text(tmp_path):
    repo = _make_repo(tmp_path, identity=True)
    shim = _shim(tmp_path, TAG_FAIL_SHIM)
    rc, err = _run_gate(repo, _env(repo, tmp_path, shim))
    assert rc == 2, err
    assert "could not tag the checkpoint" in err
    for s in ("Likely cause", "no git identity", "git config user.", "git said:"):
        assert s not in err, err


def test_with_an_identity_the_gate_still_allows(tmp_path):
    repo = _make_repo(tmp_path, identity=True)
    rc, err = _run_gate(repo, _env(repo, tmp_path))
    assert rc == 0, err
    for s in ("CHECKPOINT GATE", "Likely cause", "no git identity"):
        assert s not in err, err
    assert len(_tags(repo)) == 1
