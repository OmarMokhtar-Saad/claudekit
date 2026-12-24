"""Bisect never blames or rewrites a gone (merged/removed) member."""
from __future__ import annotations

import pytest

from claudekit.queue.bisect_apply import apply_abort, apply_culprit, apply_flaky
from tests.queue_flow.helpers.bisect_rig import BID, REPO, red_rig
from tests.queue_flow.helpers.fakes import NOW

GONE = ("merged", "removed")


def make_gone(rig, pr, state):
    with rig.store.transaction(REPO) as queue:
        entry = next(e for e in queue.entries if e.pr == pr)
        entry.state = state
        if state == "merged":
            entry.batch_id = None


def snapshot(entry):
    return (entry.state, len(entry.events), entry.batch_id, list(entry.labels),
            entry.attempts, entry.failure_reason, list(entry.failed_tests))


@pytest.mark.parametrize("gone", GONE)
@pytest.mark.parametrize("index", (0, 1), ids=["member0", "member1"])
def test_step_aborts_when_a_member_is_gone(tmp_path, index, gone):
    rig = red_rig(tmp_path, attempts=(0, 0))
    gone_pr, live_pr = index + 1, 2 - index
    make_gone(rig, gone_pr, gone)
    before = snapshot(rig.entry(gone_pr))
    result = rig.bisector.step(REPO)
    assert result.kind == "aborted"
    live = rig.entry(live_pr)
    assert (live.state, live.batch_id, live.attempts, live.failure_reason) == (
        "ready", None, 0, None)
    assert "member gone" in live.events[-1].note
    assert rig.pro.calls == [] and rig.git.calls == []
    assert snapshot(rig.entry(gone_pr)) == before
    assert rig.queue().batches[0].state == "cancelled"


@pytest.mark.parametrize("gone", GONE)
@pytest.mark.parametrize("apply", [
    lambda q, b: apply_flaky(q, b, NOW),
    lambda q, b: apply_abort(q, b, NOW, "why"),
    lambda q, b: apply_culprit(q, b, 0, ["tests/a.py::t1"], NOW),
    lambda q, b: apply_culprit(q, b, 1, ["tests/a.py::t1"], NOW),
], ids=["flaky", "abort", "culprit-other", "culprit-gone"])
def test_apply_leaves_gone_member_alone(tmp_path, apply, gone):
    rig = red_rig(tmp_path, attempts=(0, 0, 0))
    make_gone(rig, 2, gone)
    before = snapshot(rig.entry(2))
    with rig.store.transaction(REPO) as queue:
        apply(queue, next(b for b in queue.batches if b.id == BID))
    assert snapshot(rig.entry(2)) == before
    for pr in (1, 3):
        assert rig.entry(pr).batch_id is None and rig.entry(pr).events


def test_culprit_prefix_still_names_the_gone_member(tmp_path):
    rig = red_rig(tmp_path, attempts=(0, 0, 0))
    make_gone(rig, 2, "removed")
    with rig.store.transaction(REPO) as queue:
        apply_culprit(queue, queue.batches[0], 2, ["tests/a.py::t1"], NOW)
    assert "PR 1, PR 2, PR 3" in rig.entry(3).events[-1].note
