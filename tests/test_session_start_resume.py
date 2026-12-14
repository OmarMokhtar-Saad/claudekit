"""session-start lists unfinished tasks (fail-open) and the prompts are wired to the script.

Mutants this file kills: dropping the --max 3 bound, letting a corrupt task file or a
missing script change the exit code or print text, and deleting a prompt's call.
"""
import json
import os
import shutil
import subprocess
import sys

import pytest
from _task_checkpoint_helpers import ROOT, SCRIPT, make_repo, tasks_dir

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
        for name in ("task-checkpoint.py", "atomic_io.py", "task_sysinfo.py"):
            shutil.copy(OPS / name, proj / ".claude" / "operations" / "scripts" / name)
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


def test_copied_script_runs_in_the_temp_tree(tmp_path):
    proj = tree(tmp_path)
    start_tasks(proj, tmp_path, 1)
    script = proj / ".claude" / "operations" / "scripts" / "task-checkpoint.py"
    res = subprocess.run([sys.executable, str(script), "list"], capture_output=True, text=True,
                         env=dict(os.environ, CLAUDE_PROJECT_DIR=str(proj)))
    assert res.returncode == 0 and "task-0 Resume at: do thing 0" in res.stdout


def test_one_open_task_is_listed_with_resume_at(tmp_path):
    proj = tree(tmp_path)
    start_tasks(proj, tmp_path, 1)
    res = run_hook(proj)
    assert res.returncode == 0, res.stderr
    assert any("task-0" in ln and "Resume at: do thing 0" in ln for ln in task_lines(res.stdout))


def test_five_open_tasks_print_exactly_three_lines(tmp_path):
    proj = tree(tmp_path)
    start_tasks(proj, tmp_path, 5)
    res = run_hook(proj)
    assert res.returncode == 0, res.stderr
    assert len(task_lines(res.stdout)) == 3, res.stdout


def test_corrupt_task_file_fails_open(tmp_path):
    proj = tree(tmp_path)
    tasks_dir(proj).mkdir(parents=True)
    (tasks_dir(proj) / "bad.json").write_text("{nope", encoding="utf-8")
    res = run_hook(proj)
    assert res.returncode == 0, res.stderr
    assert task_lines(res.stdout) == []


def test_missing_script_fails_open(tmp_path):
    proj = tree(tmp_path, with_script=False)
    res = run_hook(proj)
    assert res.returncode == 0, res.stderr
    assert task_lines(res.stdout) == [] and "Unfinished tasks" not in res.stdout


def test_finished_task_is_not_listed(tmp_path):
    proj = tree(tmp_path)
    start_tasks(proj, tmp_path, 1)
    script = proj / ".claude" / "operations" / "scripts" / "task-checkpoint.py"
    subprocess.run([sys.executable, str(script), "done", "task-0"], check=True,
                   env=dict(os.environ, CLAUDE_PROJECT_DIR=str(proj)))
    assert task_lines(run_hook(proj).stdout) == []


WIRING = [
    (".claude/agents/verifier.md", "task-checkpoint.py verify"),
    (".claude/skills/autonomous-loop/SKILL.md", "task-checkpoint.py step"),
    (".claude/skills/autonomous-loop/SKILL.md", "task-checkpoint.py done"),
    (".claude/skills/context-keeper/SKILL.md", "task-checkpoint.py"),
    (".claude/skills/context-keeper/references/save-resume.md", "task-checkpoint.py"),
    (".claude/commands/resume-session.md", "task-checkpoint.py list --max 1"),
    (".claude/commands/resume-session.md", "task-checkpoint.py resume"),
]


@pytest.mark.parametrize("rel,needle", WIRING)
def test_prompt_names_the_script_and_subcommand(rel, needle):
    assert needle in (ROOT / rel).read_text(encoding="utf-8"), f"{rel} lacks {needle!r}"


def test_verifier_bash_allowlist_permits_the_script():
    text = (ROOT / ".claude/agents/verifier.md").read_text(encoding="utf-8")
    front = text.split("---")[1]
    tools = [ln for ln in front.splitlines() if ln.startswith("tools:")][0]
    assert '"Bash"' in tools, "verifier cannot run the script: Bash not in its tools"
    assert "Bash(" not in tools, "a Bash pattern restriction would need to name the script"
    assert SCRIPT.is_file()
