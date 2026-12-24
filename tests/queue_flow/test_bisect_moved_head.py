"""A push during a bisect aborts it uncharged: the old head cannot blame the new one."""
from __future__ import annotations

from claudekit.queue.bisect_apply import apply_culprit
from claudekit.queue.bisect_state import BisectState
from tests.queue_flow.helpers.bisect_rig import BID, REPO, TESTS, red_rig
from tests.queue_flow.helpers.fakes import NOW

NEW_HEAD = "f" * 40


def moved_rig(tmp_path):
    rig = red_rig(tmp_path, attempts=(0, 0))
    with rig.store.transaction(REPO) as queue:
        next(e for e in queue.entries if e.pr == 1).head_sha = NEW_HEAD
    return rig


def assert_aborted_uncharged(rig):
    queue = rig.queue()
    assert [(e.state, e.attempts, e.batch_id) for e in queue.entries] == [("ready", 0, None)] * 2
    for entry in queue.entries:
        assert entry.events[-1].note == "bisect aborted: head changed (no attempt charged)"
    assert queue.batches[0].state == "cancelled"


def test_step_aborts_before_any_run(tmp_path):
    rig = moved_rig(tmp_path)
    assert rig.bisector.step(REPO).kind == "aborted"
    assert rig.pro.calls == []
    assert_aborted_uncharged(rig)


def test_push_during_a_step_blames_nobody(tmp_path):
    rig = moved_rig(tmp_path)
    parent = rig.queue().batches[0]
    result = rig.bisector._finish(
        REPO, parent, BisectState(BID, tests=list(TESTS)), "culprit",
        lambda q, b: apply_culprit(q, b, 0, list(TESTS), NOW), 0)
    assert result.kind == "aborted"
    assert_aborted_uncharged(rig)
