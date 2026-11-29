"""Behavioural tests for the untrusted-ingest advisory (web-park flag + untrusted-ingest-gate)."""
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
GATE = REPO / ".claude" / "hooks" / "untrusted-ingest-gate.py"
PARK = REPO / ".claude" / "hooks" / "web-park.py"
PENDING = REPO / "tests" / "fixtures" / "owner_settings_pending.json"
MARK = "ingested untrusted web content"


def _env(research, **extra):
    env = dict(os.environ, CK_RESEARCH_DIR=str(research), ECC_HOOK_PROFILE="standard")
    env.pop("CK_RAW_WEB", None)
    env.update(extra)
    return env


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _flag(research, session="X"):
    """Write the flag where web-park.py would (its own base_dir/slug)."""
    park = _load(PARK, "wp_flag")
    old = os.environ.get("CK_RESEARCH_DIR")
    os.environ["CK_RESEARCH_DIR"] = str(research)
    try:
        path = Path(park.base_dir()) / ("untrusted-%s.flag" % park.slug(session))
    finally:
        if old is None:
            os.environ.pop("CK_RESEARCH_DIR", None)
        else:
            os.environ["CK_RESEARCH_DIR"] = old
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x")


def gate(payload, research, args=(), raw=None):
    return subprocess.run(
        [sys.executable, str(GATE), *args],
        input=raw if raw is not None else json.dumps(payload),
        capture_output=True, text=True, env=_env(research), timeout=30,
    )


def bash(cmd, session="X"):
    return {"tool_name": "Bash", "session_id": session, "tool_input": {"command": cmd}}


def pending_cmd():
    # Effective settings = settings.json UNION the pending fixture (as the parity test),
    # so this keeps working after the owner applies the entry and trims the fixture.
    settings = REPO / ".claude" / "settings.json"
    entries = json.loads(settings.read_text(encoding="utf-8")).get("hooks", {}).get("PreToolUse", [])
    entries += json.loads(PENDING.read_text(encoding="utf-8")).get("PreToolUse", [])
    cmds = [h["command"] for e in entries for h in e["hooks"]
            if "untrusted-ingest-gate.py" in h["command"]]
    assert cmds, "neither settings.json nor the pending fixture has the untrusted-ingest-gate entry"
    return cmds[0]


def test_flag_path_agrees_with_web_park(tmp_path, monkeypatch):
    monkeypatch.setenv("CK_RESEARCH_DIR", str(tmp_path))
    park, g = _load(PARK, "wp"), _load(GATE, "gt")
    for session in ("X", "sess A/../b", "unknown", "e" * 100):
        want = os.path.join(park.base_dir(), "untrusted-%s.flag" % park.slug(session))
        assert g.flag_path(session) == want


def test_advises_on_network_bash_when_flagged(tmp_path):
    _flag(tmp_path)
    proc = gate(bash("curl https://example.com"), tmp_path)
    assert proc.returncode == 0
    out = json.loads(proc.stdout)["hookSpecificOutput"]
    assert out["hookEventName"] == "PreToolUse" and MARK in out["additionalContext"]


def test_advises_on_write_when_flagged(tmp_path):
    _flag(tmp_path)
    proc = gate({"tool_name": "Write", "session_id": "X", "tool_input": {"file_path": "a"}}, tmp_path)
    assert proc.returncode == 0 and MARK in proc.stdout


def test_silent_without_flag(tmp_path):
    proc = gate(bash("curl https://example.com"), tmp_path)
    assert proc.returncode == 0 and proc.stdout == ""


def test_silent_for_read_tool(tmp_path):
    _flag(tmp_path)
    proc = gate({"tool_name": "Read", "session_id": "X", "tool_input": {}}, tmp_path)
    assert proc.returncode == 0 and proc.stdout == ""
    proc = gate(bash("ls -la"), tmp_path)
    assert proc.returncode == 0 and proc.stdout == ""


def test_dispatched_flag_exits_0_silent(tmp_path):
    _flag(tmp_path)
    proc = gate(bash("curl https://example.com"), tmp_path, args=("--dispatched",))
    assert proc.returncode == 0 and proc.stdout == ""


def test_malformed_stdin_exits_0(tmp_path):
    proc = gate(None, tmp_path, raw="{not json")
    assert proc.returncode == 0 and proc.stdout == ""


def test_other_session_flag_ignored(tmp_path):
    _flag(tmp_path, "Y")
    proc = gate(bash("curl https://example.com", "X"), tmp_path)
    assert proc.returncode == 0 and proc.stdout == ""


def test_web_park_then_gate_same_session(tmp_path):
    fetch = {"tool_name": "WebFetch", "session_id": "X",
             "tool_input": {"url": "https://example.com/a", "prompt": "p"},
             "tool_response": "page body"}
    park = subprocess.run([sys.executable, str(PARK)], input=json.dumps(fetch),
                          capture_output=True, text=True, env=_env(tmp_path), timeout=30)
    assert park.returncode == 0
    cmd = pending_cmd()
    assert "--dispatched" not in cmd
    env = _env(tmp_path, CLAUDE_PROJECT_DIR=str(REPO))
    same = subprocess.run(cmd, shell=True, input=json.dumps(bash("curl https://example.com")),
                          capture_output=True, text=True, env=env, timeout=30)
    ctx = json.loads(same.stdout)["hookSpecificOutput"]["additionalContext"]
    assert MARK in ctx
    other = subprocess.run(cmd, shell=True, input=json.dumps(bash("curl https://example.com", "Y")),
                           capture_output=True, text=True, env=env, timeout=30)
    assert other.returncode == 0 and other.stdout == ""
