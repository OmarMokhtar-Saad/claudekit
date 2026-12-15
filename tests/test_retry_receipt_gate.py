"""retry-receipt-gate.py: a redo/retry brief must carry a live-state receipt (exit 2 else)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parent.parent / ".claude" / "hooks" / "retry-receipt-gate.py"


def _run(tool="Agent", prompt="x", raw=None, profile="minimal"):
    payload = raw if raw is not None else json.dumps(
        {"tool_name": tool, "tool_input": {"prompt": prompt}})
    env = {"PATH": "/usr/bin:/bin", "ECC_HOOK_PROFILE": profile}
    return subprocess.run([sys.executable, str(HOOK)], input=payload, text=True,
                          capture_output=True, timeout=30, env=env)


@pytest.mark.parametrize("verb", ["Redo", "retry", "re-try", "restart", "recreate", "reopen"])
def test_blind_retry_is_blocked(verb):
    res = _run(prompt="%s the failed migration step." % verb)
    assert res.returncode == 2
    assert "live-state receipt" in res.stderr and "Live state:" in res.stderr


def test_blocks_under_every_profile():
    for profile in ("minimal", "standard", "strict"):
        assert _run(prompt="retry the push", profile=profile).returncode == 2


@pytest.mark.parametrize("receipt", [
    "Live state: PR #12 is open, branch pushed at abc123.",
    "verified live: nothing on origin",
    "The branch already exists on origin.",
    "First run gh pr list to see what landed.",
    "git ls-remote origin showed no branch",
])
def test_retry_with_receipt_passes(receipt):
    res = _run(prompt="Retry the push.\n%s" % receipt)
    assert res.returncode == 0 and res.stderr == ""


def test_bare_url_is_not_a_receipt():
    assert _run(prompt="Retry it, see https://example.com/pr/1").returncode == 2


def test_empty_receipt_line_is_not_a_receipt():
    assert _run(prompt="Retry it.\nLive state:").returncode == 2


def test_prompt_without_redo_passes():
    assert _run(prompt="Add a unit test for the parser.").returncode == 0


def test_word_inside_another_word_is_not_a_redo():
    assert _run(prompt="Document the retryable error class.").returncode == 0


@pytest.mark.parametrize("prompt", [
    "Retrying the failed migration.",
    "It retried twice already, fix the loop.",
    "Please rerun the job.",
    "Please re-run the job.",
    "Try again with the new flag.",
    "It was restarted overnight; check it.",
    "Recreating the branch from main.",
    "Redoing the whole step.",
    "Please re‑run the job.",
    "Please re​try the push.",
])
def test_redo_forms_are_blocked(prompt):
    """Old behaviour: rc 0 (only bare word forms were detected)."""
    assert _run(prompt=prompt).returncode == 2


@pytest.mark.parametrize("prompt", [
    "Review the retry logic in http.py",
    "Explain how restart works in systemd",
    "Document the retryable error class",
])
def test_read_only_description_of_redo_code_passes(prompt):
    assert _run(prompt=prompt).returncode == 0


def test_receipt_still_passes_new_forms():
    assert _run(prompt="Retrying the push.\nLive state: nothing on origin.").returncode == 0


@pytest.mark.parametrize("prompt", [
    "Review the retry logic, then retry the deploy.",
    "Review the failures and retry the deploy",
    "Find what broke, then rerun tests",
    "List the jobs and restart config",
])
def test_read_only_verb_before_imperative_redo_still_blocks(prompt):
    """A read-only verb before an imperative redo object must not exempt."""
    assert _run(prompt=prompt).returncode == 2


def test_other_tools_are_ignored():
    assert _run(raw=json.dumps(
        {"tool_name": "Bash", "tool_input": {"command": "retry"}})).returncode == 0


@pytest.mark.parametrize("raw", [
    "not json",
    json.dumps({"tool_name": "Agent", "tool_input": {"prompt": 5}}),
    json.dumps({"tool_name": "Task", "tool_input": "x"}),
    json.dumps(["Agent"]),
])
def test_malformed_payload_fails_closed(raw):
    assert _run(raw=raw).returncode == 2
