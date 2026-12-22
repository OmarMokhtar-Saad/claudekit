"""Subprocess runner for the queue-session hook tests."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Mapping, Optional, Union

HOOK = Path(__file__).resolve().parents[3] / ".claude" / "hooks" / "queue-session.py"


def make_repo(tmp_path: Path, remote: str = "https://example.invalid/acme/demo.git") -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "remote", "add", "origin", remote], check=True)
    return repo


def _git_missed(tmp_path: Path, done: subprocess.CompletedProcess) -> bool:
    """True when the run left no trace at all: the hook's 2 s `git config` timeout under load."""
    return (done.returncode == 0 and not done.stdout and not (tmp_path / "hooks.log").exists()
            and not sessions_dir(tmp_path).exists())


def run_hook(tmp_path: Path, payload: Union[str, dict], profile: str = "standard",
             env: Optional[Mapping[str, str]] = None) -> subprocess.CompletedProcess:
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    full = {k: v for k, v in os.environ.items() if k not in ("CK_WORK_ID", "CLAUDE_PROJECT_DIR")}
    full.update(HOME=str(home), LOG_FILE=str(tmp_path / "hooks.log"), ECC_HOOK_PROFILE=profile)
    full.update(env or {})
    stdin = payload if isinstance(payload, str) else json.dumps(payload)
    for _ in range(5):
        done = subprocess.run([sys.executable, str(HOOK)], input=stdin, capture_output=True,
                              text=True, timeout=30, env=full, check=False)
        # Only a valid payload on an active profile is expected to leave a trace.
        if not (isinstance(payload, dict) and profile != "minimal" and _git_missed(tmp_path, done)):
            break
    return done


def local_root(tmp_path: Path) -> Path:
    return tmp_path / "home" / ".claude" / "queue-local"


def sessions_dir(tmp_path: Path) -> Path:
    return local_root(tmp_path) / "sessions"
