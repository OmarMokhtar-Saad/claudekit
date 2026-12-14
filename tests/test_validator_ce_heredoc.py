"""ChaosEngine heredoc-boundary fixtures run against the shipped CommandValidator.

Every row of `validator_helpers.ce_heredoc_cases.CASES` holds the OBSERVED verdict per mode.
SAME / DIVERGENT rows assert that verdict. PINNED_DEFECT rows assert the SAFE verdict (refuse)
under `xfail(strict=True, raises=AssertionError)`: a fix flips them to XPASS = failure, forcing
the marker off, and a validator crash FAILS rather than hiding as an expected failure.
Denylist speed bump, not a sandbox (hard rule 6): defects are recorded here, not fixed.
"""

import pytest
from validator_helpers.ce_heredoc_cases import CASES, PINNED_DEFECT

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
            marks = []
            if mode in case.pinned:
                marks.append(pytest.mark.xfail(
                    strict=True, raises=AssertionError,
                    reason=f"pinned defect: {case.cid} {mode} allows what ChaosEngine refuses "
                           f"({case.ce_ref}); fix is a separate Tier 3 plan"))
            yield pytest.param(case, mode, id=f"{case.cid}-{mode}", marks=marks)


@pytest.mark.parametrize("case,mode", list(_params()))
def test_heredoc_boundary_verdict(case, mode):
    got = verdict(validator_for(mode), case.command)
    if mode in case.pinned:
        assert got == "R", f"{case.cid} ({mode}) should refuse like ChaosEngine, got allow"
        return
    assert got == getattr(case, mode), f"{case.cid} ({mode}): observed verdict changed"


def test_the_table_is_well_formed():
    ids = [c.cid for c in CASES]
    assert len(ids) == len(set(ids))
    for case in CASES:
        assert case.safe in "AR" and case.unsafe in "AR" and case.ce in "AR"
        if case.status == PINNED_DEFECT:
            assert case.ce == "R" and case.pinned
            assert all(getattr(case, mode) == "A" for mode in case.pinned)
        else:
            assert not case.pinned
    assert sum(1 for c in CASES if c.status == PINNED_DEFECT) >= 1
