"""A1: every non-PreToolUse registry row is wired in settings.json or listed in docs_only.

Effective settings = settings.json UNION tests/fixtures/owner_settings_pending.json
(entries the owner has yet to apply). No xfail: a stale pending entry fails loudly.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HOOKS = REPO / ".claude" / "hooks"
REGISTRY = HOOKS / "dispatch-registry.json"
SETTINGS = REPO / ".claude" / "settings.json"
PENDING = REPO / "tests" / "fixtures" / "owner_settings_pending.json"


def _commands(settings_hooks, event):
    return [h["command"] for entry in settings_hooks.get(event, []) for h in entry["hooks"]]


def _settings():
    return json.loads(SETTINGS.read_text(encoding="utf-8"))["hooks"]


def _pending():
    return json.loads(PENDING.read_text(encoding="utf-8"))


def _effective():
    merged = {k: list(v) for k, v in _settings().items()}
    for event, entries in _pending().items():
        merged.setdefault(event, []).extend(entries)
    return merged


def _row_is_wired(row, commands):
    file_re = r"(?:^|/)" + re.escape(row["file"]) + r"(?=[\"'\s]|$)"
    args = row.get("args", [])
    events = [args[i + 1] for i, a in enumerate(args[:-1]) if a == "--event"]
    for cmd in commands:
        if not re.search(file_re, cmd):
            continue
        if all(re.search(r"--event " + re.escape(x) + r"(?=[\"'\s]|$)", cmd) for x in events):
            return True
    return False


def _registry():
    return json.loads(REGISTRY.read_text(encoding="utf-8"))


def test_every_non_pretooluse_row_is_wired_or_docs_only():
    registry = _registry()
    docs_only = {(d["event"], d["id"]) for d in registry["docs_only"]}
    effective = _effective()
    missing = []
    for event, rows in registry["events"].items():
        if event == "PreToolUse":
            continue
        for row in rows:
            if _row_is_wired(row, _commands(effective, event)):
                continue
            if (event, row["id"]) not in docs_only:
                missing.append("%s/%s" % (event, row["id"]))
    assert not missing, "registry rows neither wired nor docs_only: %s" % missing


def test_docs_only_entries_name_real_rows():
    registry = _registry()
    for entry in registry["docs_only"]:
        ids = [r["id"] for r in registry["events"].get(entry["event"], [])]
        assert entry["id"] in ids, entry
        assert entry["reason"].strip(), entry


def test_registered_hook_files_exist():
    for event, rows in _registry()["events"].items():
        for row in rows:
            assert (HOOKS / row["file"]).is_file(), "%s/%s -> %s" % (event, row["id"], row["file"])


def test_pending_entries_absent_from_settings():
    settings = _settings()
    for event, entries in _pending().items():
        for entry in entries:
            assert entry not in settings.get(event, []), (
                "owner already applied %s entry; trim tests/fixtures/owner_settings_pending.json"
                % event
            )


def test_registry_doc_states_exit2_honoured_on_stop():
    doc = " ".join(_registry()["_doc"])
    assert "honoured on PreToolUse, Stop and SubagentStop" in doc
    assert "is only honoured on PreToolUse" not in doc


def test_dispatch_comment_not_claiming_noise():
    text = (HOOKS / "dispatch.sh").read_text(encoding="utf-8")
    assert "would be noise" not in text
    assert "exit 2 is honoured by Stop/SubagentStop" in text


def test_row_match_uses_delimited_token():
    row = {"file": "reflection-gate.py", "args": ["--event", "Stop"]}
    bad = "python3 \"$ROOT/.claude/hooks/xreflection-gate.py\" --event Stop'"
    good = "python3 \"$ROOT/.claude/hooks/reflection-gate.py\" --event Stop'"
    stopx = "python3 \"$ROOT/.claude/hooks/reflection-gate.py\" --event StopX'"
    assert not _row_is_wired(row, [bad])
    assert _row_is_wired(row, [good])
    assert not _row_is_wired(row, [stopx])


def test_owner_stop_entry_blocks_end_to_end(tmp_path):
    cmd = next(c for c in _commands(_effective(), "Stop") if "reflection-gate.py" in c)
    project = tmp_path / "project"
    (project / ".claude").mkdir(parents=True)
    (project / ".claude" / "hooks").symlink_to(HOOKS, target_is_directory=True)
    env = dict(
        os.environ,
        CLAUDE_PROJECT_DIR=str(project),
        CLAUDEKIT_HOOK_LOG=str(tmp_path / "hooks.log"),
        CLAUDEKIT_REFLECTION_DIR=str(tmp_path / "ledger"),
        CLAUDEKIT_REFLECTION_INBOX=str(tmp_path / "inbox"),
        ECC_HOOK_PROFILE="standard",
    )
    session = "parity-session-0001"
    gate = str(HOOKS / "reflection-gate.py")
    for i, name in enumerate(("a", "b")):
        failure = {"hook_event_name": "PostToolUseFailure", "session_id": session,
                   "tool_name": "Bash", "tool_use_id": "t%d" % i,
                   "tool_input": {"command": "pytest -q tests/%s.py" % name},
                   "error": "Command exited with non-zero status code 1"}
        subprocess.run([sys.executable, gate, "--event", "PostToolUseFailure"],
                       input=json.dumps(failure), text=True, capture_output=True,
                       env=env, timeout=60)

    def stop(extra):
        payload = dict({"hook_event_name": "Stop", "session_id": session}, **extra)
        return subprocess.run(cmd, shell=True, input=json.dumps(payload), text=True,
                              capture_output=True, env=env, timeout=60)

    assert stop({}).returncode == 2
    assert stop({"stop_hook_active": True}).returncode == 0
