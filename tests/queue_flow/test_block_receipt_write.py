"""block-no-verify.sh denies writes to receipts and queue-inbox paths, every profile."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.queue_flow.helpers.block_hook import HOOK, run_block, tool_payload

PROFILES = ("standard", "minimal")
RECEIPT = "/w/repo/.git/claudekit/receipts/abc.json"
INBOX = "/Users/Shared/ckq/inbox/x.json"
HOME_INBOX = "~/.claude/queue/inbox/x.json"
TEXT = "use ck receipt / ck ship"
GRANT_TEXT = "grants come only from the owner's typed /queue prompt"


@pytest.mark.parametrize("profile", PROFILES)
@pytest.mark.parametrize("tool,key", [
    ("Write", "file_path"), ("Edit", "file_path"), ("MultiEdit", "file_path"),
    ("NotebookEdit", "notebook_path"),
])
@pytest.mark.parametrize("path", [RECEIPT, INBOX, HOME_INBOX])
def test_write_tools_blocked(tool, key, path, profile):
    r = run_block(tool_payload(tool, **{key: path}), profile)
    assert r.returncode == 2
    assert TEXT in r.stderr


@pytest.mark.parametrize("profile", PROFILES)
@pytest.mark.parametrize("cmd", [
    "echo {} > /w/.git/claudekit/receipts/a.json",
    "cat /w/.git/claudekit/receipts/a.json",
    'cat "/Users/Shared/q/inbox/x.json"',
    "rm -rf /Users/Shared/q/inbox",
])
def test_bash_blocked(cmd, profile):
    r = run_block(tool_payload("Bash", command=cmd), profile)
    assert r.returncode == 2
    assert TEXT in r.stderr


@pytest.mark.parametrize("profile", PROFILES)
@pytest.mark.parametrize("cmd", [
    "ck queue grant --json -",
    "echo {} | claudekit queue grant --json -",
    "ssh host ck queue grant --json -",
])
def test_grant_command_blocked(cmd, profile):
    r = run_block(tool_payload("Bash", command=cmd), profile)
    assert r.returncode == 2
    assert GRANT_TEXT in r.stderr


@pytest.mark.parametrize("cmd", ["ck queue status", "ck queue mine"])
def test_other_queue_commands_allowed(cmd):
    r = run_block(tool_payload("Bash", command=cmd))
    assert (r.returncode, r.stderr) == (0, "")


def test_top_level_and_input_scopes_blocked():
    assert run_block({"file_path": RECEIPT}).returncode == 2
    assert run_block({"input": {"path": INBOX}}).returncode == 2


@pytest.mark.parametrize("profile", PROFILES)
@pytest.mark.parametrize("payload", [
    tool_payload("Write", file_path="/tmp/x.py"),
    tool_payload("Write", file_path="/tmp/n.md", content="see claudekit/receipts/ here"),
    tool_payload("Bash", command="ls -la"),
    tool_payload("Bash", command="ck ship --dry-run"),
    tool_payload("Bash", command="ck receipt --check"),
    tool_payload("Bash", command="git status"),
    tool_payload("Edit", file_path="src/claudekit/queue/receipt.py"),
    tool_payload("Edit", file_path="tests/queue_flow/test_receipt.py"),
    tool_payload("Bash", command="ls ~/Documents/inbox/"),
])
def test_allowed(payload, profile):
    r = run_block(payload, profile)
    assert (r.returncode, r.stderr) == (0, "")


def test_no_verify_and_force_push_still_denied():
    r = run_block(tool_payload("Bash", command="git commit --no-verify -m x"))
    assert r.returncode == 2 and "--no-verify" in r.stderr
    r = run_block(tool_payload("Bash", command="git push --force origin main"))
    assert r.returncode == 2


def test_unparseable_payload_standard_still_denies():
    assert run_block("not json at all").returncode == 2


def test_block_removed_lets_write_through(tmp_path: Path):
    """Mutation (a): without the marked block the receipts write is allowed."""
    src = HOOK.read_text()
    mutant = re.sub(r"# >>> queue-path-block.*?# <<< queue-path-block\n", "", src, flags=re.S)
    assert mutant != src
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    (hooks / "lib.sh").write_text((HOOK.parent / "lib.sh").read_text())
    m = hooks / "block-no-verify.sh"
    m.write_text(mutant)
    payload = tool_payload("Write", file_path=RECEIPT)
    assert run_block(payload, "standard", hook=HOOK).returncode == 2
    assert run_block(payload, "standard", hook=m).returncode == 0
