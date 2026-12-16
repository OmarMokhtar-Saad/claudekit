"""ce2-hooks A-F19: loop-detect re-advises a persisting loop, bounded."""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / ".claude" / "hooks" / "loop-detect.py"


def _call(project, tool_input=None, session="s-1"):
    env = dict(os.environ, ECC_HOOK_PROFILE="standard", CLAUDE_PROJECT_DIR=str(project))
    payload = json.dumps({"session_id": session, "tool_name": "Bash",
                          "tool_input": tool_input or {"command": "ls"}})
    return subprocess.run([sys.executable, str(HOOK)], input=payload, text=True,
                          capture_output=True, timeout=30, env=env)


def _advice(res):
    if not res.stdout.strip():
        return None
    return json.loads(res.stdout)["hookSpecificOutput"]["additionalContext"]


def _run(project, count, tool_input=None):
    return [_advice(_call(project, tool_input)) for _ in range(count)]


def _state(project, session="s-1"):
    path = project / ".claude" / "runtime" / ("loop-detect-%s.json" % session)
    return json.loads(path.read_text(encoding="utf-8"))


def _key(command):
    blob = json.dumps({"command": command}, sort_keys=True, separators=(",", ":"))
    return "Bash:" + hashlib.sha256(blob.encode("utf-8")).hexdigest()


def test_persisting_loop_is_advised_again(tmp_path):
    """Old: one advice in 9 identical calls."""
    out = _run(tmp_path, 9)
    assert [i + 1 for i, a in enumerate(out) if a] == [3, 9]
    assert "reminder 1 of 2" in out[8]


def test_advice_is_capped_at_three_per_key(tmp_path):
    out = _run(tmp_path, 30)
    assert [i + 1 for i, a in enumerate(out) if a] == [3, 9, 15]


def test_broken_loop_is_not_re_advised(tmp_path):
    _run(tmp_path, 3)
    for i in range(20):
        _call(tmp_path, {"command": "other-%d" % i})
    assert _run(tmp_path, 2) == [None, None]


def test_old_state_file_does_not_trigger_instant_re_advice(tmp_path):
    key = _key("ls")
    path = tmp_path / ".claude" / "runtime" / "loop-detect-s-1.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"calls": [key] * 3, "advised": [key]}), encoding="utf-8")
    assert _advice(_call(tmp_path)) is None
    assert key in _state(tmp_path)["adv"]


def test_first_advice_text_unchanged(tmp_path):
    assert "same call repeated 3 times: change approach" in _run(tmp_path, 3)[2]


def test_adv_state_is_bounded(tmp_path):
    for i in range(60):
        _run(tmp_path, 3, {"command": "cmd-%d" % i})
    state = _state(tmp_path)
    assert len(state["adv"]) <= 50 and len(state["advised"]) <= 50
