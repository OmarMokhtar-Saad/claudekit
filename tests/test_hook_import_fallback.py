"""C3: hooks must say how to fix a missing claudekit import, and still log when present."""
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
LIB = REPO / ".claude" / "hooks" / "lib.sh"


def _run(tmp_path, pythonpath, shim=False):
    log = tmp_path / "hooks.log"
    root = tmp_path / "root"
    root.mkdir(exist_ok=True)
    env = dict(os.environ, ECC_HOOK_PROFILE="minimal", LOG_FILE=str(log),
               CLAUDE_PROJECT_DIR=str(root), CLAUDE_SESSION_ID="s1",
               PYTHONPATH=pythonpath)
    if shim:
        d = tmp_path / "shim"
        d.mkdir(exist_ok=True)
        p = d / "python3"
        p.write_text(f'#!/bin/sh\nexec "{sys.executable}" -S "$@"\n')
        p.chmod(0o755)
        env["PATH"] = str(d) + os.pathsep + env["PATH"]
    proc = subprocess.run(
        ["bash", "-c",
         f'source "{LIB}"; ck_emit_hook_decision PreToolUse h t 0 0 0 Bash 5 ""'],
        capture_output=True, text=True, env=env, timeout=60,
        cwd=str(root))
    return proc, log, root


def test_warn_names_pip_install(tmp_path):
    proc, log, _ = _run(tmp_path, "", shim=True)
    text = (log.read_text() if log.exists() else "") + proc.stderr
    assert "pip install claudekit-agents" in text


def test_event_written_when_importable(tmp_path):
    proc, log, root = _run(tmp_path, str(REPO / "src"))
    events = list((root / ".claude" / "runtime" / "events").glob("*.jsonl"))
    assert events, (proc.stderr, log.read_text() if log.exists() else "")
    assert '"hook_decision"' in events[0].read_text()
