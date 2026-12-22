"""An unreachable Pro keeps the batch up to a cap, and never costs the entry an attempt."""

from __future__ import annotations

from tests.queue_flow.helpers.dispatch_fakes import Rig
from tests.queue_flow.helpers.outage_rig import CAP, offline, online, ready, suite


def started(tmp_path):
    rig = Rig(tmp_path, [ready()])
    assert rig.tick().started
    return rig


def test_incident_outage_keeps_batch_and_collects_green(tmp_path):
    rig = started(tmp_path)
    suite(rig, "running")
    rig.tick(60)
    offline(rig)
    for _ in range(33):  # up to t+2040
        rig.tick(60)
    queue = rig.queue()
    assert [b.state for b in queue.batches] == ["testing"]
    assert queue.entries[0].attempts == 0
    online(rig)
    suite(rig, "done", exit=0, duration_s=1215)
    rig.tick(60)
    queue = rig.queue()
    assert [b.state for b in queue.batches] == ["would_land"]
    assert queue.entries[0].attempts == 0 and queue.entries[0].state != "failed"


def test_unreachable_waits_until_the_cap(tmp_path):
    rig = started(tmp_path)
    offline(rig)
    rig.tick(CAP - 1)
    assert rig.queue().batches[0].state == "testing"
    rig.tick(2)
    assert rig.queue().batches[0].state == "cancelled"


def test_outage_past_cap_requeues_without_attempt(tmp_path):
    rig = started(tmp_path)
    ready_at = rig.queue().entries[0].ready_at
    rig.pause()  # no rebuild in the tick that gives up
    offline(rig)
    rig.tick(CAP + 1)
    entry = rig.queue().entries[0]
    assert (entry.state, entry.attempts, entry.batch_id) == ("ready", 0, None)
    assert "needs-owner" not in entry.labels and entry.ready_at == ready_at
    assert any("no attempt charged" in (e.note or "") for e in entry.events)


def test_three_long_outages_never_fail_the_entry(tmp_path):
    rig = Rig(tmp_path, [ready()])
    for _ in range(3):
        online(rig)
        rig.tick()  # builds, unless a batch is still open
        offline(rig)
        rig.tick(CAP + 1)
    entry = rig.queue().entries[0]
    assert entry.attempts == 0 and entry.state != "failed"


def test_error_reply_after_long_silence_charges(tmp_path):
    """An ``error`` reply proves the Pro answers, so the heartbeat rule still charges."""
    rig = started(tmp_path)
    rig.pause()
    rig.pro.replies["status"] = {"ok": False, "kind": "error", "verb": "status"}
    rig.tick(700)
    queue = rig.queue()
    assert queue.batches[0].state == "cancelled" and queue.entries[0].attempts == 1
    assert "runner heartbeat lost, requeued" in [e.note for e in queue.entries[0].events]
