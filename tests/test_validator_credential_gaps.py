"""Credential URL guard: line continuations are joined, and documented limits stay pinned (audit B-F2, B-F3)."""

import pytest

from claudekit.security.command_validator import credential_url_violation

NL = "\\\n"  # backslash + newline: a shell line continuation


@pytest.mark.parametrize("command", [
    f"git clone {NL}https://user:pass@host/r.git",
    f"git{NL} clone https://user:pass@host/r.git",
    f"git clone https://user:{NL}pass@host/r.git",
])
def test_line_continuation_does_not_hide_credentials(command):
    """Old behaviour: the newline was a separator, so each half passed and the command was allowed."""
    assert credential_url_violation(command) is not None


def test_space_after_continuation_splits_the_shell_word():
    """Not a bypass: the space after the continuation makes `pass@host` a separate word."""
    assert credential_url_violation(f"git clone https://user:{NL} pass@host/r.git") is None


@pytest.mark.parametrize("command", [
    "git subtree add --remote https://u:p@h/r.git",
    "git archive --remote=https://u:p@h/r.git HEAD",
    "git clone https://u:pa/ss@h/r.git",
    "git clone https://oauth2:@h/r.git",
    "x=https://u:p@h/r; git clone $x",
])
def test_documented_limits_stay_allowed(command):
    """Documented limit, pinned; see audit B-F3. Widening the guard is an owner decision."""
    assert credential_url_violation(command) is None
