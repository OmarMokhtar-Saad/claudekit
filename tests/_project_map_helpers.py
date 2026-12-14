"""Shared helpers for the project-map tests."""
import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / ".claude" / "operations" / "scripts" / "project-map.py"


def run(args, project, cwd=None, extra_env=None, python_args=()):
    env = dict(os.environ)
    env["CLAUDEKIT_PROJECT_ROOT"] = str(project)
    env["ECC_HOOK_PROFILE"] = "standard"
    env.pop("CLAUDEKIT_MAP_DIR", None)
    env.pop("CLAUDEKIT_MAP_MAX_BYTES", None)
    env.update(extra_env or {})
    return subprocess.run(
        [sys.executable, *python_args, str(SCRIPT)] + list(args),
        capture_output=True, text=True, env=env, cwd=str(cwd) if cwd else None, timeout=120,
    )


def write(project, rel, text):
    path = Path(project) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text, encoding="utf-8")
    return path


def make_project(tmp_path):
    project = tmp_path / "proj"
    write(project, "pkg/a.py", '"""Alpha module for tests."""\nX = 1\n')
    write(project, "pkg/b.py", "# Bravo helper\nY = 2\n")
    write(project, "bin/run.sh", "#!/bin/sh\n# Runs the thing\necho hi\n")
    write(project, "docs/one.md", "---\ndescription: Front matter desc\n---\n# Ignored\n")
    write(project, "docs/two.md", "# Two heading\ntext\n")
    write(project, "web/app.js", "/**\n * App entry point\n */\nvar a = 1;\n")
    write(project, "svc/main.go", "// Package svc does things.\npackage svc\n")
    write(project, "data/conf.json", '{"a": 1}\n')
    write(project, "data/blob.bin", b"\x00\x01\x02binary")
    write(project, "data/big.txt", b"x" * (2 * 1024 * 1024))
    return project


def map_text(project):
    return (Path(project) / ".claude" / "project-map.md").read_text(encoding="utf-8")


def map_lines(project):
    return map_text(project).splitlines()


def summary(proc):
    """Parse the one-line build summary into a dict of ints."""
    m = re.search(r"project-map: (\d+) files, (\d+) refreshed, (\d+) reused, (\d+) dropped, "
                  r"(\d+) skipped, (\d+) bytes", proc.stdout + proc.stderr)
    assert m, proc.stdout + proc.stderr
    keys = ["files", "refreshed", "reused", "dropped", "skipped", "bytes"]
    return dict(zip(keys, map(int, m.groups())))


def git_init(project):
    subprocess.run(["git", "init", "-q"], cwd=str(project), check=True)
