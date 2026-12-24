"""A batch with a member that left the queue never lands; a landed one still recovers."""
from __future__ import annotations

from dataclasses import replace

import pytest

from tests.queue_flow.helpers.land_fakes import REPO, TOKEN, FakeTokens, bid, land_rig, staging

A, B = 100, 101


def _entry(rig, pr):
    return next(e for e in rig.queue().entries if e.pr == pr)


def _drop(rig, state):
    """B leaves the batch: ``merged`` frees its batch_id, ``removed`` keeps it."""
    with rig.store.transaction(REPO) as queue:
        entry = next(e for e in queue.entries if e.pr == B)
        entry.state = state
        if state == "merged":
            entry.batch_id = None


@pytest.mark.parametrize("state", ["merged", "removed"])
def test_gone_member_goes_stale_without_push(tmp_path, state):
    rig = land_rig(tmp_path)
    _drop(rig, state)  # the forge still reports B open with the same head
    report = rig.step()
    assert "land_stale:member_gone" in report.notes
    assert rig.git.pushes == []
    assert _entry(rig, A).state == "ready"
    assert rig.batch().state == "cancelled"
    assert _entry(rig, B).state == state


class DroppingTokens(FakeTokens):
    """B is removed while the token is being minted."""

    def __init__(self, rig):
        super().__init__()
        self.rig = rig

    def token_for(self, slug):
        _drop(self.rig, "removed")
        return TOKEN


def test_member_removed_during_token_mint_is_not_pushed(tmp_path):
    rig = land_rig(tmp_path)
    rig.lander.d = replace(rig.lander.d, tokens=DroppingTokens(rig))
    report = rig.step()
    assert rig.git.pushes == []
    assert f"landed:{bid(1)}" not in report.notes
    assert rig.batch().state == "would_land"
    assert _entry(rig, B).state == "removed"


def test_crash_recovery_marks_removed_same_head_merged(tmp_path):
    rig = land_rig(tmp_path)
    _drop(rig, "removed")
    rig.git.trunk = staging(1)
    report = rig.step()
    assert f"land_recovered:{bid(1)}" in report.notes
    assert rig.git.pushes == []
    assert _entry(rig, B).state == "merged"
