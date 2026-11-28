#!/usr/bin/env python3
"""test-protect-gate.py - PreToolUse: protected roles may not edit tests or eval criteria
unless an approved plan lists the path in `Files:`.

Identity is the payload field `agent_type` (else the `agentType` of the agent's
`<transcript>.meta.json`, as context-budget-gate.py `_agent_type`). The main session
carries no `agent_type` and is not this gate's business (plan-gate covers it).

Protected paths (fnmatch on the project-relative path): tests/**, *_test.*, test_*.py,
evals/definitions/**. Allowed iff some `.claude/plans/plan-*.md` passes
`review-record.py plan-check <plan> --path <rel>` (same contract as plan-lib.sh
`pg_authorised`).

FAILS CLOSED: a payload that cannot be parsed blocks (exit 2 + stderr, kit hard rule 2).
Honest limit: a denylist speed bump, not a sandbox.
"""
import fnmatch
import glob
import json
import os
import subprocess
import sys

# Roles whose edits to tests/criteria need a plan `Files:` entry. Future roles (for
# example a dedicated implementer role) are deliberately not listed until they exist.
PROTECTED_ROLES = ("tester",)

PROTECTED_GLOBS = ("tests/*", "*_test.*", "test_*.py", "*/test_*.py", "*/*_test.*",
                   "evals/definitions/*")


def _deny(message):
    sys.stderr.write("test-protect-gate: BLOCKED. %s\n" % message)
    sys.exit(2)


def _agent_type(payload):
    value = payload.get("agent_type")
    if isinstance(value, str) and value.strip():
        return value.strip()
    transcript = payload.get("transcript_path")
    if isinstance(transcript, str) and transcript.endswith(".jsonl"):
        try:
            with open(transcript[:-6] + ".meta.json", "r", encoding="utf-8") as handle:
                meta = json.load(handle)
            value = meta.get("agentType") if isinstance(meta, dict) else None
            if isinstance(value, str) and value.strip():
                return value.strip()
        except Exception:
            pass
    return None


def _relpath(root, tool_input):
    raw = None
    for key in ("file_path", "path", "notebook_path"):
        if isinstance(tool_input.get(key), str) and tool_input[key]:
            raw = tool_input[key]
            break
    if raw is None:
        return None
    abs_path = raw if os.path.isabs(raw) else os.path.join(root, raw)
    try:
        rel = os.path.relpath(os.path.realpath(abs_path), os.path.realpath(root))
    except ValueError:
        return None
    if rel.startswith(".."):
        return None
    return rel.replace(os.sep, "/")


def _is_protected(rel):
    return any(fnmatch.fnmatchcase(rel, pat) for pat in PROTECTED_GLOBS)


def _plan_lists(root, rel):
    recorder = os.path.join(root, ".claude", "operations", "scripts", "review-record.py")
    if not os.path.isfile(recorder):
        return False
    for plan in sorted(glob.glob(os.path.join(root, ".claude", "plans", "plan-*.md"))):
        try:
            done = subprocess.run(
                ["python3", recorder, "plan-check", plan, "--path", rel],
                cwd=root, capture_output=True, timeout=30)
        except Exception:
            continue
        if done.returncode == 0:
            return True
    return False


def main():
    try:
        payload = json.loads(sys.stdin.read())
        if not isinstance(payload, dict):
            raise ValueError("payload is not an object")
    except Exception:
        _deny("could not parse the tool payload; refusing to run an unverified edit.")
    agent = _agent_type(payload)
    if agent not in PROTECTED_ROLES:
        return 0
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        _deny("tool_input missing for a protected role.")
    root = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    rel = _relpath(root, tool_input)
    if rel is None or not _is_protected(rel):
        return 0
    if _plan_lists(root, rel):
        return 0
    _deny("role '%s' may not edit %s: no approved plan lists it in Files:. "
          "Ask the main session to add it to the plan." % (agent, rel))
    return 2


if __name__ == "__main__":
    sys.exit(main())
