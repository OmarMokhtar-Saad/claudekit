"""ChaosEngine heredoc-boundary fixtures run against the shipped CommandValidator.

Every row of `validator_helpers.ce_heredoc_cases.CASES` holds the OBSERVED verdict per mode.
SAME / DIVERGENT rows assert that verdict. The former pinned defects (interpreter-fed heredocs,
`source`/`.` reading stdin) are now refused by the heredoc ask tier and asserted as SAME rows.
Denylist speed bump, not a sandbox (hard rule 6).
"""

import pytest
from validator_helpers.ce_heredoc_cases import CASES

from claudekit.security.command_validator import CommandValidator

MODES = ("safe", "unsafe")


def verdict(validator, command: str) -> str:
    allowed, _reason = validator.validate(command)
    return "A" if allowed else "R"


def validator_for(mode: str):
    return CommandValidator() if mode == "safe" else CommandValidator(safe_mode=False)


def _params():
    for case in CASES:
        for mode in MODES:
            yield pytest.param(case, mode, id=f"{case.cid}-{mode}")


@pytest.mark.parametrize("case,mode", list(_params()))
def test_heredoc_boundary_verdict(case, mode):
    got = verdict(validator_for(mode), case.command)
    assert got == getattr(case, mode), f"{case.cid} ({mode}): observed verdict changed"


def test_the_table_is_well_formed():
    ids = [c.cid for c in CASES]
    assert len(ids) == len(set(ids))
    for case in CASES:
        assert case.safe in "AR" and case.unsafe in "AR" and case.ce in "AR"
