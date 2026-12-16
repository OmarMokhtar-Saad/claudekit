"""A-F13: hook commands in .claude/settings.json must work when CLAUDE_PROJECT_DIR is unset.

Old behaviour: the post-edit-diagnostics entry ran
`python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/post-edit-diagnostics.py"` with no fallback, so with
the variable unset it resolved to `/.claude/hooks/...` and python failed with "can't open file".
The other hooks fall back to `git rev-parse --show-toplevel`, then `pwd`.
"""
import json
import os
import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SETTINGS = REPO / ".claude" / "settings.json"
BARE_DIR = re.compile(r"\$CLAUDE_PROJECT_DIR/|\$\{CLAUDE_PROJECT_DIR\}/")


def _hook_commands():
    data = json.loads(SETTINGS.read_text(encoding="utf-8"))
    for event, groups in data.get("hooks", {}).items():
        for group in groups:
            for hook in group.get("hooks", []):
                command = hook.get("command", "")
                if ".claude/hooks/" in command:
                    yield event, command


def test_no_hook_command_uses_CLAUDE_PROJECT_DIR_without_a_fallback():
    bare = [f"{event}: {cmd}" for event, cmd in _hook_commands() if BARE_DIR.search(cmd)]
    assert bare == [], "hook commands need ${CLAUDE_PROJECT_DIR:-...} fallback:\n" + "\n".join(bare)


def test_post_edit_diagnostics_used_to_fail_with_CLAUDE_PROJECT_DIR_unset():
    commands = [cmd for _, cmd in _hook_commands() if "post-edit-diagnostics.py" in cmd]
    assert len(commands) == 1
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
    env["ECC_HOOK_PROFILE"] = "minimal"
    proc = subprocess.run(
        ["bash", "-c", commands[0]], input="{}", cwd=REPO, env=env,
        capture_output=True, text=True, timeout=60,
    )
    assert "can't open file" not in proc.stderr, proc.stderr
    assert proc.returncode == 0, proc.stderr
