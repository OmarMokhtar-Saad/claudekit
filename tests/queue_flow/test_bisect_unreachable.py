"""An unreachable or sleeping Pro never costs a bisect an attempt."""
from __future__ import annotations

from datetime import timedelta

from claudekit.queue import batch
from claudekit.queue.checks import iso_utc
from claudekit.queue.pro_client import ProUnreachable
from tests.queue_flow.helpers.bisect_rig import BID, REPO, red_rig
from tests.queue_flow.helpers.dispatch_fakes import Rig
from tests.queue_flow.helpers.fakes import NOW
from tests.queue_flow.helpers.lease_rig import ready, reply


def _pass(rig, seconds):
    rig.clock.moment += timedelta(seconds=seconds)


def test_unreachable_start_waits_then_resends_same_args(tmp_path):
    rig = red_rig(tmp_path)
    rig.pro.unreachable = True
    assert rig.bisector.step(REPO).kind == "wait"
    assert rig.queue().batches[0].state == "bisecting"
    assert all(rig.entry(pr).attempts == 0 for pr in (1, 2, 3, 4))
    rig.pro.unreachable = False
    assert rig.run().kind == "culprit"
    assert rig.pro.calls[1] == rig.pro.calls[0]


def test_unreachable_poll_outlasting_heartbeat_waits(tmp_path):
    rig = red_rig(tmp_path, heartbeat_s=100, unreachable_cap_s=500)
    rig.bisector.step(REPO)
    rig.pro.unreachable = True
    _pass(rig, 101)
    assert rig.bisector.step(REPO).kind == "wait"


def test_past_the_cap_requeues_without_charge(tmp_path):
    rig = red_rig(tmp_path, attempts=(2, 0, 0, 0), unreachable_cap_s=500)
    rig.pro.unreachable = True
    rig.bisector.step(REPO)
    _pass(rig, 501)
    assert rig.bisector.step(REPO).kind == "aborted"
    entry = rig.entry(1)
    assert entry.attempts == 2 and batch.NEEDS_OWNER not in entry.labels
    assert entry.state == "ready"
    assert entry.events[-1].note.endswith("(no attempt charged)")


def test_a_busy_answer_refreshes_the_anchor(tmp_path):
    rig = red_rig(tmp_path, unreachable_cap_s=500)
    rig.pro.unreachable = True
    assert rig.bisector.step(REPO).kind == "wait"
    rig.pro.unreachable, rig.pro.busy = False, True
    _pass(rig, 400)
    assert rig.bisector.step(REPO).kind == "wait"
    rig.pro.unreachable, rig.pro.busy = True, False
    _pass(rig, 400)
    assert rig.bisector.step(REPO).kind == "wait"


def test_suspended_result_reruns_the_same_step(tmp_path):
    rig = red_rig(tmp_path)
    rig.bisector.step(REPO)
    rig.pro.suspended = True
    assert rig.bisector.step(REPO).kind == "wait"
    saved = rig.sidecar.load(BID)
    assert saved.reruns == [] and saved.started is False
    rig.pro.suspended = False
    assert rig.run().kind == "culprit"


def test_follow_up_holds_the_bisect_and_still_alerts(tmp_path):
    ready_at = iso_utc(NOW - timedelta(minutes=5))
    rig = Rig(tmp_path, [ready(1, ready_at=ready_at), ready(2, ready_at=ready_at)],
              batch_cap=4, heartbeat_s=100, unreachable_cap_s=5000)
    rig.tick()
    reply(rig, "done", exit=1, failed_tests=["tests/a.py::t"], duration_s=9)
    rig.tick(10)
    assert rig.queue().batches[0].state == "bisecting"

    def unreachable(*_):
        raise ProUnreachable("ssh_failed")

    rig.pro.replies["status"] = unreachable
    rig.tick(101)
    assert rig.queue().batches[0].state == "bisecting"
    rig.tick(1200)
    queue = rig.queue()
    assert queue.batches[0].state == "bisecting"
    for entry in queue.entries:
        assert entry.over_20min
        assert "over 20 min: red" in [event.note for event in entry.events]
