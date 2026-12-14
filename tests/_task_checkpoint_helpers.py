"""Shared setup for the task-checkpoint tests: script path, CLI runner, temp git repo."""
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / ".claude" / "operations" / "scripts" / "task-checkpoint.py"


def load_module():
    spec = importlib.util.spec_from_file_location("task_checkpoint", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("task_checkpoint", mod)
    spec.loader.exec_module(mod)
    return mod


def git(repo, *args):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                          text=True, env=env).stdout.strip()


def make_repo(path, commit=True):
    path.mkdir(parents=True, exist_ok=True)
    git(path, "init", "-q")
    if commit:
        commit_file(path, "a")
    return path


def commit_file(repo, name):
    (Path(repo) / name).write_text(name, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "-c", "commit.gpgsign=false", "commit", "-q", "-m", name)


def cli(project, *args, env=None, cwd=None):
    """Run the script as a subprocess against `project` as the claudekit root."""
    full = dict(os.environ, CLAUDE_PROJECT_DIR=str(project), TMPDIR=str(project))
    for key in ("CK_TASK_NOW", "CK_TASK_BOOT_EPOCH", "CK_RESUME_STALE_DAYS"):
        full.pop(key, None)
    full.update(env or {})
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True,
                          text=True, env=full, cwd=str(cwd or project), timeout=60)


def tasks_dir(project):
    return Path(project) / ".claude" / "state" / "tasks"
