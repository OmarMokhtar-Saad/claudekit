"""Shared setup for the git-state guard tests: real scratch repos + the real hook.

Every helper builds REAL git state (bare origin, linked worktrees, stashes, commits) and
`run_guard` spawns the real hook as a subprocess with `ECC_HOOK_PROFILE` forced, so a
verdict can only come from the hook reading that state.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Dict, Optional

from _worktree_fixtures import clean_env, git

REPO = Path(__file__).resolve().parent.parent
HOOK = REPO / ".claude" / "hooks" / "concurrency-guard.py"
IDENT = {
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@e.com",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@e.com",
}


def g(cwd, *args, check=True):
    return git(cwd, *args, check=check, env=IDENT)


def make_repo(root: Path, worktrees=("a", "b")) -> Dict[str, Path]:
    """Repo `main` (pushed to a bare origin) plus one linked worktree per name.

    Returns {"main": path, "origin": path, <name>: worktree path}; branch == name.
    """
    origin = root / "origin.git"
    main = root / "main"
    subprocess.run(["git", "init", "-q", "--bare", str(origin)], check=True, env=clean_env())
    subprocess.run(["git", "init", "-q", "-b", "main", str(main)], check=True, env=clean_env())
    (main / "README").write_text("base\n")
    g(main, "add", "README")
    g(main, "commit", "-q", "-m", "base")
    g(main, "remote", "add", "origin", str(origin))
    g(main, "push", "-q", "origin", "main")
    out = {"main": main, "origin": origin}
    for name in worktrees:
        out[name] = root / name
        g(main, "worktree", "add", "-q", "-b", name, str(out[name]), "main")
    return out


def make_repo_no_remote(root: Path, worktrees=("a", "b")) -> Dict[str, Path]:
    """Like `make_repo` but with no remote at all (so no remote-tracking refs)."""
    main = root / "main"
    subprocess.run(["git", "init", "-q", "-b", "main", str(main)], check=True, env=clean_env())
    (main / "README").write_text("base\n")
    g(main, "add", "README")
    g(main, "commit", "-q", "-m", "base")
    out = {"main": main}
    for name in worktrees:
        out[name] = root / name
        g(main, "worktree", "add", "-q", "-b", name, str(out[name]), "main")
    return out


def commit(wt: Path, name: str) -> str:
    (wt / name).write_text(name + "\n")
    g(wt, "add", name)
    g(wt, "commit", "-q", "-m", name)
    return g(wt, "rev-parse", "HEAD").stdout.strip()


def stash(wt: Path, text: str = "x") -> None:
    """Make a tracked change in `wt` and stash it (subject names wt's branch)."""
    (wt / "README").write_text(text + "\n")
    g(wt, "stash", "push", "-q")


def branch_at_new_commit(repo: Path, name: str, parent: str = "main") -> str:
    """Create local branch `name` one commit ahead of `parent`, without a checkout."""
    tree = g(repo, "rev-parse", parent + "^{tree}").stdout.strip()
    sha = g(repo, "commit-tree", tree, "-p", parent, "-m", name).stdout.strip()
    g(repo, "branch", name, sha)
    return sha


def run_guard(command, cwd, profile="standard", extra_env=None, hook: Optional[Path] = None,
              log: Optional[Path] = None, payload_extra: Optional[dict] = None):
    body = {"tool_name": "Bash", "tool_input": {"command": command}}
    body.update(payload_extra or {})
    payload = json.dumps(body)
    env = dict(os.environ)
    for name in ("CK_ALLOW_BROAD_GIT", "CLAUDE_PROJECT_DIR"):
        env.pop(name, None)
    env["ECC_HOOK_PROFILE"] = profile
    env["LOG_FILE"] = str(log) if log else "/dev/null"
    env.update(extra_env or {})
    return subprocess.run(
        ["python3", str(hook or HOOK)], input=payload, capture_output=True, text=True,
        cwd=str(cwd), env=env, timeout=60,
    )


def verdict(command, cwd, code, rule=None, **kw):
    """Run the guard and assert exit code (and the rule id on stderr when denied)."""
    p = run_guard(command, cwd, **kw)
    assert p.returncode == code, (command, p.returncode, p.stderr)
    assert p.stdout == ""
    if rule:
        assert rule in p.stderr, (command, p.stderr)
    return p


def escape_and_minimal(command, cwd, tmp_path, rule):
    """Shared contract: denied by default, escape allows + WARN, minimal = WOULD-BLOCK."""
    verdict(command, cwd, 2, rule)
    log = tmp_path / "escape.log"
    verdict(command, cwd, 0, extra_env={"CK_ALLOW_BROAD_GIT": "1"}, log=log)
    assert "WARN" in log.read_text()
    log2 = tmp_path / "minimal.log"
    verdict(command, cwd, 0, profile="minimal", log=log2)
    assert "WOULD-BLOCK" in log2.read_text()


def fake_git_dir(tmp_path: Path) -> Path:
    d = tmp_path / "fakebin"
    d.mkdir()
    exe = d / "git"
    exe.write_text("#!/bin/sh\nexit 1\n")
    exe.chmod(0o755)
    return d
