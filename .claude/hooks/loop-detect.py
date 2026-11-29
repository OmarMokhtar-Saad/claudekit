#!/usr/bin/env python3
"""loop-detect.py - PostToolUse (advisory): flag a tool call repeated verbatim.

Counts calls keyed by (tool_name, sha256 of the normalised tool_input) over the last 20
calls of the session. The 3rd identical call in the window emits one additionalContext
line ("same call repeated 3 times: change approach"); at most one advisory per key.
State: .claude/runtime/loop-detect-<session>.json (<=20 calls, <=50 advised keys).
Never blocks (always exit 0), fail-open on any error, silent under ECC_HOOK_PROFILE=minimal.
Owner wiring: a PostToolUse row, matcher "", running this file.
stdlib only, py3.9.
"""
import hashlib
import json
import os
import re
import sys

WINDOW = 20
THRESHOLD = 3
MAX_ADVISED = 50
ADVICE = "loop-detect: same call repeated 3 times: change approach."


def _key(tool, tool_input):
    blob = json.dumps(tool_input, sort_keys=True, separators=(",", ":"), default=str)
    return "%s:%s" % (tool, hashlib.sha256(blob.encode("utf-8")).hexdigest())


def _state_path(payload):
    root = os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or os.getcwd()
    session = re.sub(r"[^A-Za-z0-9_.-]", "_", str(payload.get("session_id") or "nosession"))[:64]
    return os.path.join(root, ".claude", "runtime", "loop-detect-%s.json" % session)


def _load(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            state = json.load(fh)
        calls, advised = state.get("calls"), state.get("advised")
        if isinstance(calls, list) and isinstance(advised, list):
            return {"calls": [str(c) for c in calls][-WINDOW:],
                    "advised": [str(a) for a in advised][-MAX_ADVISED:]}
    except (OSError, ValueError, AttributeError):
        pass
    return {"calls": [], "advised": []}


def advise(payload):
    """The advisory text for this call, or None. Mutates the state file."""
    tool = payload.get("tool_name") or payload.get("name")
    tool_input = payload.get("tool_input")
    if not isinstance(tool, str) or not isinstance(tool_input, dict):
        return None
    path = _state_path(payload)
    state = _load(path)
    key = _key(tool, tool_input)
    state["calls"] = (state["calls"] + [key])[-WINDOW:]
    note = None
    if state["calls"].count(key) >= THRESHOLD and key not in state["advised"]:
        state["advised"] = (state["advised"] + [key])[-MAX_ADVISED:]
        note = ADVICE
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(state, fh)
    return note


def main():
    if (os.environ.get("ECC_HOOK_PROFILE") or "").strip().lower() == "minimal":
        return 0
    try:
        payload = json.loads(sys.stdin.read() or "")
        if not isinstance(payload, dict):
            return 0
        note = advise(payload)
        if note:
            sys.stdout.write(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PostToolUse", "additionalContext": note}}))
    except Exception:  # fail-open: advisory only
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
