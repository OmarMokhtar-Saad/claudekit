"""Shared setup for the read-dedupe tests (real hook and mutants)."""

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / ".claude" / "hooks" / "read-dedupe.py"


def run_hook(tmp_path, tool, tool_input, session="s1", hook=None, env=None, raw=None):
    """Run the hook as a subprocess with a PostToolUse payload."""
    payload = raw if raw is not None else json.dumps(
        {"session_id": session, "tool_name": tool, "tool_input": tool_input})
    full_env = dict(os.environ)
    full_env.pop("CK_NO_READ_DEDUPE", None)
    full_env["ECC_HOOK_PROFILE"] = "standard"
    full_env["CLAUDE_PROJECT_DIR"] = str(tmp_path)
    full_env.update(env or {})
    return subprocess.run([sys.executable, str(hook or HOOK)], input=payload,
                          capture_output=True, text=True, env=full_env, cwd=str(tmp_path))


def read(path, offset=None, limit=None):
    tool_input = {"file_path": path}
    if offset is not None:
        tool_input["offset"] = offset
    if limit is not None:
        tool_input["limit"] = limit
    return "Read", tool_input


def edit(path, tool="Edit"):
    return tool, {"file_path": path}


def hint_of(result):
    """additionalContext from stdout, or "" when the hook was silent."""
    if not result.stdout.strip():
        return ""
    return json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]


def mutant_copy(tmp_path, old, new):
    """Copy the hook with `old` replaced by `new`; fails if the replacement is a no-op."""
    source = HOOK.read_text(encoding="utf-8")
    assert old in source, "anchor not found: %r" % old
    mutated = source.replace(old, new)
    assert mutated != source
    target = tmp_path / "mutant-read-dedupe.py"
    target.write_text(mutated, encoding="utf-8")
    return target


def state_rows(tmp_path, path, session="s1"):
    state_file = tmp_path / ".claude" / "hooks" / ".state" / ("read-dedupe-%s.json" % session)
    data = json.loads(state_file.read_text(encoding="utf-8"))
    return data["paths"][os.path.normpath(path)]["rows"]


def state_json(tmp_path, session="s1"):
    state_file = tmp_path / ".claude" / "hooks" / ".state" / ("read-dedupe-%s.json" % session)
    return json.loads(state_file.read_text(encoding="utf-8"))


def hints(tmp_path, calls, session="s1", hook=None):
    """Run each (tool, input) call in order; return the list of hint strings ('' = silent)."""
    out = []
    for tool, tool_input in calls:
        result = run_hook(tmp_path, tool, tool_input, session=session, hook=hook)
        assert result.returncode == 0 and result.stderr == ""
        out.append(hint_of(result))
    return out
