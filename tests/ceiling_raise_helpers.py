"""Shared setup for the ceiling-raise gate tests: a real temp git repo and a subprocess runner."""

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "check-ceiling-raise.py"

LINT = ".claude/lint-baseline.json"
FLOOR = "src/claudekit/context_floor.py"
BUDGET = "src/claudekit/lint.py"
CI = ".github/workflows/ci.yml"
BANDIT = ".bandit-baseline.json"


def lint_json(budget=40, lines=None, waivers=None):
    return json.dumps({"new_command_budget": budget, "command_lines": lines or {"a.md": 100},
                       "skill_agent_waivers": waivers or {}})


def floor_py(n=1000):
    return 'BUDGETS = {"CLAUDE.md": %d, "skills": 500}\n' % n


def ci_yml(n=85):
    return "run: pytest --cov-fail-under=%d\n" % n


BASE_FILES = {
    LINT: lint_json(),
    FLOOR: floor_py(),
    BUDGET: "NEW_COMMAND_BUDGET = 40\n",
    CI: ci_yml(),
    BANDIT: json.dumps({"results": []}),
}


def git(root, *args):
    cmd = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args]
    return subprocess.run(cmd, cwd=str(root), capture_output=True, text=True, check=True).stdout


def write(root, files):
    for rel, body in files.items():
        p = Path(root) / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")


def make_repo(tmp_path):
    root = Path(tmp_path)
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q", "-b", "main")
    write(root, BASE_FILES)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    return root, git(root, "rev-parse", "HEAD").strip()


def commit(root, files, message="change"):
    write(root, files)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message)


def run_gate(root, base, *args):
    cmd = [sys.executable, str(SCRIPT), "--root", str(root), "--base", base, *args]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=30)
