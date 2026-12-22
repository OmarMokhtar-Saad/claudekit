"""A failed entry whose PR was merged by hand is synced to ``merged``."""

from __future__ import annotations

from tests.queue_flow.helpers.dispatch_fakes import Rig, facts
from tests.queue_flow.helpers.outage_rig import ready


def failed_rig(tmp_path, forge_state):
    seeded = ready(state="failed", failure_reason="runner_lost", labels=["needs-owner"])
    rig = Rig(tmp_path, [seeded])
    rig.forge.by_pr[1] = facts(state=forge_state, head_sha=seeded.head_sha)
    return rig


def test_failed_entry_merged_by_hand_becomes_merged(tmp_path):
    rig = failed_rig(tmp_path, "merged")
    rig.tick()
    entry = rig.queue().entries[0]
    assert entry.state == "merged"
    assert entry.merged_at and entry.failure_reason is None
    assert "needs-owner" not in entry.labels


def test_failed_entry_closed_unmerged_stays_failed(tmp_path):
    rig = failed_rig(tmp_path, "closed")
    rig.tick()
    entry = rig.queue().entries[0]
    assert (entry.state, entry.failure_reason) == ("failed", "runner_lost")
    assert "needs-owner" in entry.labels
