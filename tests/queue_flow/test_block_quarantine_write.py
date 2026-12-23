"""block-no-verify.sh denies agent access to the quarantine list and journal, every profile."""
from __future__ import annotations

from pathlib import Path

import pytest

from tests.queue_flow.helpers.block_hook import HOOK, run_block, tool_payload

PROFILES = ("strict", "standard", "minimal")
TEXT = "only the owner edits the quarantine list"
PATTERN = "*quarantine.json*|*quarantine.log*)"
LIST = "/Users/x/.claude/queue/quarantine.json"
JOURNAL = "/Users/x/.claude/queue/quarantine.log"

DENIED = [
    tool_payload("Write", file_path=LIST),
    tool_payload("Edit", file_path=LIST),
    tool_payload("Write", file_path=JOURNAL),
    tool_payload("Write", file_path=LIST.upper()),
    tool_payload("Bash", command="echo {} > ~/.claude/queue/quarantine.json"),
    tool_payload("Bash", command="cd ~/.claude/queue && echo {} > quarantine.json"),
    tool_payload("Bash", command="echo {} > QUARANTINE.JSON"),
    tool_payload("Bash", command='echo x >> "quarantine.log"'),
    tool_payload("Bash", command="cp /tmp/q ~/.claude/queue/quarantine.json"),
]


@pytest.mark.parametrize("profile", PROFILES)
@pytest.mark.parametrize("payload", DENIED)
def test_denied(payload, profile):
    r = run_block(payload, profile)
    assert r.returncode == 2
    assert TEXT in r.stderr


@pytest.mark.parametrize("profile", PROFILES)
@pytest.mark.parametrize("payload", [
    tool_payload("Bash", command="ck queue quarantine"),
    tool_payload("Write", file_path="/w/docs/queue-flow/QUARANTINE.md"),
    tool_payload("Write", file_path="/tmp/n.md", content="edit quarantine.json"),
    tool_payload("Edit", file_path="src/claudekit/queue/quarantine.py"),
])
def test_allowed(payload, profile):
    r = run_block(payload, profile)
    assert (r.returncode, r.stderr) == (0, "")


@pytest.mark.parametrize("payload", [
    tool_payload("Write", file_path=LIST),
    tool_payload("Write", file_path=JOURNAL),
])
def test_pattern_removed_lets_write_through(payload, tmp_path: Path):
    """Mutation: with the pattern replaced by one that never matches, the write is allowed."""
    src = HOOK.read_text()
    assert PATTERN in src
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    (hooks / "lib.sh").write_text((HOOK.parent / "lib.sh").read_text())
    mutant = hooks / "block-no-verify.sh"
    mutant.write_text(src.replace(PATTERN, "no-such-name)"))
    assert run_block(payload, "standard").returncode == 2
    assert run_block(payload, "standard", hook=mutant).returncode == 0
