"""Delivery check of dod-stop-gate.py: code edited after the last commit/push/PR is stale."""
import sys

import pytest
from _dod_stop_fixtures import (
    HOOKS,
    bash,
    edit,
    result,
    run_hook_io,
    stop_payload,
    system_message,
    write_transcript,
)

sys.path.insert(0, str(HOOKS))
import dod_checks  # noqa: E402
import dod_cmd  # noqa: E402

TESTED = [bash("pytest -q", "b1"), result("b1")]
BLOCK = {"CK_DOD_DELIVERY": "block"}


def _deliver(command):
    return [edit(), bash(command, "d1"), result("d1")]


def _run(tmp_path, lines, extra_env=None):
    path = write_transcript(tmp_path, lines)
    return run_hook_io(stop_payload(path), extra_env=extra_env)


@pytest.mark.parametrize("command", ["git commit -m m", "gh pr create --fill"])
def test_edit_after_delivery_warns(tmp_path, command):
    lines = _deliver(command) + [edit("b.py", "e2")] + TESTED
    code, out, err = _run(tmp_path, lines)
    assert code == 0 and err == ""
    assert dod_checks.DELIVERY_MSG in system_message(out)


def test_edit_after_delivery_blocks_when_opted_in(tmp_path):
    lines = _deliver("git commit -m m") + [edit("b.py", "e2")] + TESTED
    code, _, err = _run(tmp_path, lines, BLOCK)
    assert code == 2 and dod_checks.DELIVERY_MSG in err


@pytest.mark.parametrize("lines", [
    [edit()] + TESTED + [bash("git commit -m m", "d1"), result("d1")],
    [bash("sed -i s/a/b/ a.py && git commit -m m", "d1"), result("d1")] + TESTED,
    [edit()] + TESTED,
])
def test_no_stale_delivery_is_silent(tmp_path, lines):
    assert _run(tmp_path, lines, BLOCK)[:2] == (0, "")


def test_off_is_silent(tmp_path):
    lines = _deliver("git commit -m m") + [edit("b.py", "e2")] + TESTED
    assert _run(tmp_path, lines, {"CK_DOD_DELIVERY": "off"})[:2] == (0, "")


def test_command_words_ignore_quoted_text():
    words = dod_cmd.command_words('echo "git push"; git push origin x')
    assert len([w for w in words if w.startswith("git push")]) == 1


def test_event_kind_classification():
    assert dod_checks.event_kind("Bash", {"command": "git -C d push"}) == "push"
    assert dod_checks.event_kind("Bash", {"command": "git commit -m 'git push'"}) == "commit"
    assert dod_checks.event_kind("Bash", {"command": 5}) is None
    assert dod_checks.event_kind("Bash", "x") is None
    assert dod_checks.event_kind("Agent", {"subagent_type": "verifier"}) is None
    assert dod_checks.event_kind("Task", {"subagent_type": "reviewer"}) == "review"
