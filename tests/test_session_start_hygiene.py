"""The repo-hygiene line must run whether or not a project graph exists.

It used to sit inside the graph check's else-branch, so it ran only when
project-graph.json was missing.
"""
import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / ".claude" / "hooks" / "session-start.sh"
STARTUP = json.dumps({"hook_event_name": "SessionStart", "source": "startup"})


def project(tmp_path, with_graph):
    scripts = tmp_path / ".claude" / "operations" / "scripts"
    scripts.mkdir(parents=True)
    (scripts / "repo-hygiene.py").write_text("print('HYG-RAN')\n", encoding="utf-8")
    (scripts / "project-graph.py").write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
    if with_graph:
        (tmp_path / ".claude" / "project-graph.json").write_text("{}", encoding="utf-8")
    return tmp_path


def run(tmp_path):
    env = dict(os.environ)
    env["CLAUDE_PROJECT_DIR"] = str(tmp_path)
    env["ECC_HOOK_PROFILE"] = "standard"
    env.pop("CK_RAW_OUTPUT", None)
    env.pop("CK_SESSION_START_BRIEF", None)
    return subprocess.run(
        ["bash", str(HOOK)], cwd=tmp_path, capture_output=True, text=True, env=env,
        timeout=60, input=STARTUP,
    )


@pytest.mark.parametrize("with_graph", [True, False])
def test_hygiene_line_runs_with_or_without_graph(tmp_path, with_graph):
    result = run(project(tmp_path, with_graph))
    assert "HYG-RAN" in result.stdout, result.stdout + result.stderr
