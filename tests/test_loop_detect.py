"""F3: loop-detect.py (PostToolUse advisory, never blocks)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parent.parent / ".claude" / "hooks" / "loop-detect.py"


def _call(project, tool="Bash", tool_input=None, session="s-1", profile="standard", raw=None):
    env = dict(os.environ, ECC_HOOK_PROFILE=profile, CLAUDE_PROJECT_DIR=str(project))
    payload = raw if raw is not None else json.dumps({
        "session_id": session, "tool_name": tool,
        "tool_input": tool_input if tool_input is not None else {"command": "ls"}})
    return subprocess.run([sys.executable, str(HOOK)], input=payload, text=True,
                          capture_output=True, timeout=30, env=env)


def _advice(res):
    if not res.stdout.strip():
        return None
    out = json.loads(res.stdout)["hookSpecificOutput"]
    assert out["hookEventName"] == "PostToolUse"
    return out["additionalContext"]


def test_third_identical_call_advises(tmp_path):
    results = [_call(tmp_path) for _ in range(3)]
    assert all(r.returncode == 0 for r in results)
    assert _advice(results[0]) is None and _advice(results[1]) is None
    assert "same call repeated 3 times: change approach" in _advice(results[2])


def test_different_args_no_advice(tmp_path):
    for i in range(6):
        res = _call(tmp_path, tool_input={"command": "ls %d" % i})
        assert _advice(res) is None


def test_advice_once_per_key(tmp_path):
    advice = [_advice(_call(tmp_path)) for _ in range(6)]
    assert sum(a is not None for a in advice) == 1


def test_state_bounded(tmp_path):
    for i in range(70):
        _call(tmp_path, tool_input={"command": "c%d" % i})
    state = json.loads((tmp_path / ".claude" / "runtime" / "loop-detect-s-1.json").read_text())
    assert len(state["calls"]) <= 20
    assert len(state["advised"]) <= 50
    for i in range(60):
        for _ in range(3):
            _call(tmp_path, tool_input={"command": "rep%d" % i})
    state = json.loads((tmp_path / ".claude" / "runtime" / "loop-detect-s-1.json").read_text())
    assert len(state["advised"]) <= 50


def test_bad_payload_exit0(tmp_path):
    for raw in ("{not json", "[]", json.dumps({"tool_name": "Bash", "tool_input": 5})):
        res = _call(tmp_path, raw=raw)
        assert res.returncode == 0
        assert res.stdout.strip() == ""


def test_minimal_profile_silent(tmp_path):
    for _ in range(4):
        res = _call(tmp_path, profile="minimal")
        assert res.returncode == 0 and res.stdout.strip() == ""
    assert not (tmp_path / ".claude" / "runtime").exists()


@pytest.mark.parametrize("spelling", ["Minimal", " MINIMAL "])
def test_non_canonical_minimal_spelling_still_advises(tmp_path, spelling):
    results = [_call(tmp_path, profile=spelling) for _ in range(3)]
    assert all(r.returncode == 0 for r in results)
    assert "same call repeated 3 times: change approach" in _advice(results[2])
