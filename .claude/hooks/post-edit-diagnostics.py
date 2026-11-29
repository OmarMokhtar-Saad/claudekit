#!/usr/bin/env python3
"""
post-edit-diagnostics.py - PostToolUse (Edit|Write): lint a just-edited Python file.

Runs `ruff check --output-format=concise <file>` for a `.py` file_path and returns the
findings as hookSpecificOutput.additionalContext (<= 2000 chars) so the model sees them on
the next turn. Exit-0 stdout without that shape never reaches context.

Fail-open everywhere: silent on a clean file, a missing ruff, a timeout, a non-.py path or a
bad payload. ECC_HOOK_PROFILE=minimal disables it. JS/TS stays with format-typecheck.sh.
Wired directly in settings.json; its dispatch-registry row is for parity (only PreToolUse is dispatched).
"""

import json
import os
import shutil
import subprocess
import sys

MAX_CHARS = 2000
TIMEOUT_S = 10


def diagnostics(payload):
    """Bounded ruff findings for the edited file, or None."""
    if payload.get("tool_name") not in ("Edit", "Write", "MultiEdit"):
        return None
    tool_input = payload.get("tool_input")
    path = tool_input.get("file_path") if isinstance(tool_input, dict) else None
    if not isinstance(path, str) or not path.endswith(".py") or not os.path.isfile(path):
        return None
    ruff = shutil.which("ruff")
    if not ruff:
        return None
    try:
        proc = subprocess.run(
            [ruff, "check", "--output-format=concise", path],
            capture_output=True, text=True, timeout=TIMEOUT_S,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 1:  # 0 = clean, 2 = ruff itself failed
        return None
    findings = proc.stdout.strip()
    if not findings:
        return None
    text = "post-edit-diagnostics (ruff) for %s:\n%s" % (path, findings)
    return text[:MAX_CHARS]


def main():
    if os.environ.get("ECC_HOOK_PROFILE", "") == "minimal":
        return 0
    try:
        payload = json.loads(sys.stdin.read() or "{}")
        if not isinstance(payload, dict):
            return 0
        text = diagnostics(payload)
        if text:
            sys.stdout.write(json.dumps({
                "hookSpecificOutput": {
                    "hookEventName": "PostToolUse",
                    "additionalContext": text,
                }
            }))
    except Exception:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
