"""Deleting main/master on a remote is refused (audit B-V1, owner decision YES)."""

import pytest

from claudekit.security.command_validator import CommandValidator

SAFE = CommandValidator()
LABEL = "delete main/master on a remote"


def _blocked(command: str) -> bool:
    ok, reason = SAFE.validate(command)
    return (not ok) and LABEL in reason


@pytest.mark.parametrize("command", [
    "git push origin --delete main",
    "git push origin :main",
    "git push origin -d master",
    "git push -d origin refs/heads/main",
    "git push origin :refs/heads/master",
])
def test_remote_delete_of_main_is_blocked(command):
    """Old behaviour: all blocked cases were allowed."""
    assert _blocked(command)


@pytest.mark.parametrize("command", [
    "git push origin main",
    "git push origin --delete feat",
    "git push origin :feat",
    "git push origin --delete feature/main-fix",
    "git push origin -d main-v2",
    "git push --dry-run origin main",
    "git push origin feat:main",
])
def test_other_pushes_stay_allowed(command):
    assert not _blocked(command)
