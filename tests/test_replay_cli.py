"""ck replay CLI against a tmp events file."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

SRC = str(Path(__file__).resolve().parent.parent / "src")
sys.path.insert(0, SRC)

from claudekit.enforcement import eventlog  # noqa: E402


def _rec(handler):
    return eventlog.new_event(
        "hook_decision", "s1", event="PreToolUse", handler=handler, tier="blocking",
        exit_code=2, decision="DENY", merged_decision="DENY", tool_name="Write",
        duration_ms=5, stderr_preview="x")


def test_cli_prints_projection_and_divergence(tmp_path):
    events = tmp_path / ".claude" / "runtime" / "events"
    events.mkdir(parents=True)
    log = events / "s1.jsonl"
    golden = tmp_path / "golden.jsonl"
    eventlog.append(str(log), _rec("a"))
    eventlog.append(str(log), _rec("b"))
    eventlog.append(str(golden), _rec("a"))
    eventlog.append(str(golden), _rec("c"))
    env = dict(os.environ, PYTHONPATH=SRC)
    proc = subprocess.run(
        [sys.executable, "-m", "claudekit.cli.main", "replay", "s1",
         "--until", "1", "--against", str(golden)],
        cwd=str(tmp_path), env=env, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    assert out["projection"]["count"] == 2
    assert out["divergence"]["index"] == 1
