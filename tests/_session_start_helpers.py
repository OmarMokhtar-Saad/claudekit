"""Shared helpers for the session-start task tests: temp claudekit tree, hook runner."""
import json
import os
import shutil
import subprocess
import sys

from _task_checkpoint_helpers import ROOT, make_repo

HOOKS = ROOT / ".claude" / "hooks"
OPS = ROOT / ".claude" / "operations" / "scripts"
STARTUP = json.dumps({"hook_event_name": "SessionStart", "source": "startup"})


def tree(tmp_path, with_script=True):
    """A temp claudekit tree: the hook, its siblings and (optionally) the ops script."""
    proj = tmp_path / "proj"
    (proj / ".claude" / "hooks").mkdir(parents=True)
    for name in ("session-start.sh", "lib.sh", "prompt-injection-scanner.sh"):
        shutil.copy(HOOKS / name, proj / ".claude" / "hooks" / name)
    for src in sorted(HOOKS.glob("*.py")) + sorted(HOOKS.glob("*.json")):
        shutil.copy(src, proj / ".claude" / "hooks" / src.name)
    if with_script:
        (proj / ".claude" / "operations" / "scripts").mkdir(parents=True)
        for src in sorted(OPS.glob("task*.py")) + [OPS / "atomic_io.py"]:
            shutil.copy(src, proj / ".claude" / "operations" / "scripts" / src.name)
    return proj


def run_hook(proj):
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(proj), ECC_HOOK_PROFILE="standard")
    env.pop("CK_SESSION_START_BRIEF", None)
    return subprocess.run(["bash", str(proj / ".claude" / "hooks" / "session-start.sh")],
                          cwd=proj, capture_output=True, text=True, env=env, timeout=60,
                          input=STARTUP)


def start_tasks(proj, tmp_path, count):
    repo = make_repo(tmp_path / "repo")
    script = proj / ".claude" / "operations" / "scripts" / "task-checkpoint.py"
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(proj), TMPDIR=str(tmp_path))
    for i in range(count):
        args = [sys.executable, str(script)]
        subprocess.run(args + ["start", f"task-{i}", "--workdir", str(repo)], check=True,
                       capture_output=True, env=env)
        subprocess.run(args + ["step", f"task-{i}", "s1", "--next", f"do thing {i}"],
                       check=True, capture_output=True, env=env)


def task_lines(out):
    return [ln for ln in out.splitlines() if "Resume at:" in ln]
