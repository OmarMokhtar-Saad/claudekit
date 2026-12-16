"""Heredoc ask tier: interpreter-fed heredocs are refused with `Needs confirmation (...)`.

Behavioral: every assertion calls the real validator. Denylist speed bump, not a sandbox.
"""

import re
import time
from pathlib import Path

import pytest
from validator_helpers.heredoc_ask_cases import (
    ALLOW_ROWS,
    ASK_ALONE,
    ASK_ROWS,
    DENY_OUTRANKS_ASK,
    TIMING_INPUTS,
)

from claudekit.security import command_validator
from claudekit.security.command_validator import CommandValidator
from claudekit.security.heredoc import _quoted_heredoc_bodies
from claudekit.security.heredoc_ask import ASK_PREFIX, DESTRUCTIVE_BODY_RE, heredoc_ask_reason

MODES = ("safe", "unsafe")


def check(mode, cmd):
    """'A' allowed, 'R' refused, 'R*' refused with the ask prefix."""
    allowed, reason = CommandValidator(safe_mode=(mode == "safe")).validate(cmd)
    if allowed:
        return "A"
    return "R*" if reason.startswith(ASK_PREFIX) else "R"


def _rows():
    for kind, rows in (("ask", ASK_ROWS), ("allow", ALLOW_ROWS)):
        for i, (cmd, safe, unsafe) in enumerate(rows):
            for mode, want in (("safe", safe), ("unsafe", unsafe)):
                yield pytest.param(cmd, mode, want, id=f"{kind}{i}-{mode}")


@pytest.mark.parametrize("cmd,mode,want", list(_rows()))
def test_ask_table(cmd, mode, want):
    got = check(mode, cmd)
    # safe-mode "R" means the allowlist refused first; the ask prefix is only pinned for "R*"
    if want == "R":
        assert got in ("R", "R*"), (cmd, mode, got)
    else:
        assert got == want, (cmd, mode, got)


def test_deny_outranks_ask():
    for mode in MODES:
        allowed, reason = CommandValidator(safe_mode=(mode == "safe")).validate(DENY_OUTRANKS_ASK)
        assert not allowed and not reason.startswith(ASK_PREFIX), (mode, reason)
    allowed, reason = CommandValidator(safe_mode=False).validate(ASK_ALONE)
    assert not allowed and reason.startswith(ASK_PREFIX), reason


def test_quoted_heredoc_bodies():
    two = _quoted_heredoc_bodies("cat <<'A' <<'B'\none\nA\ntwo\nB")
    assert [b for _o, b in two] == ["one", "two"]
    tabbed = _quoted_heredoc_bodies("cat <<-'A'\n\tbody\n\tA")
    assert [b for _o, b in tabbed] == ["\tbody"]
    assert _quoted_heredoc_bodies("cat <<'A'\nnever closed") == []


def test_mutant_removing_the_call_allows_every_ask_row(monkeypatch):
    validator = CommandValidator(safe_mode=False)
    assert all(not validator.validate(cmd)[0] for cmd, _s, _u in ASK_ROWS)
    monkeypatch.setattr(command_validator, "heredoc_ask_reason", lambda c: None)
    assert all(validator.validate(cmd)[0] for cmd, _s, _u in ASK_ROWS)


def test_destructive_tokens_match_command_rules():
    text = (Path(command_validator.__file__).parent / "command_rules.py").read_text()
    rows = [ln for ln in text.splitlines()
            if "rmtree|os" in ln or "rmSync|rmdirSync" in ln]
    assert len(rows) == 2, rows
    tokens = []
    for row in rows:
        group = re.search(r"\(\?:([^)]*(?:\([^)]*\))?[^)]*)\)'", row)
        assert group, row
        tokens += group.group(1).split("|")
    assert tokens
    for tok in tokens:
        sample = re.sub(r"\\(.)", r"\1", re.sub(r"\\b$", "", tok))
        assert DESTRUCTIVE_BODY_RE.search(sample), tok


@pytest.mark.parametrize("payload", TIMING_INPUTS)
def test_adversarial_inputs_are_fast(payload):
    start = time.perf_counter()
    heredoc_ask_reason(payload)
    assert time.perf_counter() - start < 1.0
