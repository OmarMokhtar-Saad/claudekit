from __future__ import annotations

from datetime import timedelta

from claudekit.queue.checks import iso_utc
from tests.queue_flow.helpers.dispatch_fakes import Rig
from tests.queue_flow.helpers.fakes import NOW, make_entry

STAGING = "d" * 40


def ready(pr=1, **kw):
    fields = dict(pr=pr, state="ready", ready_at="2026-12-20T11:00:00Z")
    fields.update(kw)
    return make_entry(**fields)


def reply(rig, state, nonce=None, lock="same", **result):
    """A fake ``status`` answer for the newest batch."""
    def build(batch_id, _nonce):
        if not rig.queue().batches:  # build-gate probe before any batch exists
            return {"ok": True, "kind": "ok", "verb": "status", "suite": None, "lock": None}
        batch = rig.queue().batches[-1]
        suite = {"state": state, "nonce": nonce or batch.nonce, "sha": STAGING,
                 "result": result or None}
        held = None
        if lock == "same":
            held = {"batch_id": batch_id, "lease_until": iso_utc(NOW + timedelta(minutes=5))}
        elif lock:
            held = {"batch_id": batch_id, "lease_until": iso_utc(lock)}
        return {"ok": True, "kind": "ok", "verb": "status", "suite": suite, "lock": held}
    rig.pro.replies["status"] = build


def started(tmp_path, entries=None, **cfg):
    rig = Rig(tmp_path, entries or [ready()], **cfg)
    assert rig.tick().started
    rig.pause()
    return rig


def test_lost_requeues_at_front_with_cancel(tmp_path):
    rig = started(tmp_path, [ready(1), ready(2, ready_at="2026-12-20T11:30:00Z")])
    reply(rig, "lost")
    rig.tick(10)
    queue = rig.queue()
    first = queue.entries[0]
    assert (first.state, first.batch_id, first.ready_at) == ("ready", None, "2026-12-20T11:00:00Z")
    assert "needs-owner" in first.labels and first.attempts == 1
    assert queue.batches[0].state == "cancelled"
    assert [v for v, _ in rig.pro.calls].count("cancel") == 1


def test_lease_grace_window(tmp_path):
    for delta, lost in ((59, False), (61, True)):
        rig = started(tmp_path / str(delta))
        reply(rig, "running", lock=NOW - timedelta(seconds=delta - 10))
        rig.tick(10)
        assert (rig.queue().batches[0].state == "cancelled") is lost


def test_silence_threshold(tmp_path):
    rig = started(tmp_path)
    rig.pro.replies["status"] = {"ok": False, "kind": "error"}
    rig.tick(540)
    assert rig.queue().batches[0].state == "testing"
    rig.tick(61)
    assert rig.queue().batches[0].state == "cancelled"


def test_nonce_mismatch_is_lost(tmp_path):
    rig = started(tmp_path)
    reply(rig, "running", nonce="f" * 32)
    rig.pro.replies["status"] = lambda b, n: {"ok": True, "kind": "mismatch"}
    rig.tick(10)
    assert rig.queue().batches[0].state == "cancelled"


def test_green_would_land_and_not_rebatched(tmp_path):
    rig = Rig(tmp_path, [ready()])
    rig.tick()
    reply(rig, "done", exit=0, duration_s=120, failed_tests=[])
    rig.tick(10)
    queue = rig.queue()
    assert queue.batches[0].state == "would_land"
    assert (queue.entries[0].state, queue.entries[0].batch_id) == ("ready", queue.batches[0].id)
    assert queue.stats.pro_reachable_at is not None
    rig.tick(10)
    assert len(rig.queue().batches) == 1
    assert rig.queue().entries[0].position is None


def test_red_with_cap_4_holds_batch(tmp_path):
    rig = Rig(tmp_path, [ready(1), ready(2)], batch_cap=4)
    rig.tick()
    reply(rig, "done", exit=1, failed_tests=["tests/a.py::t"], duration_s=9)
    rig.tick(10)
    queue = rig.queue()
    assert queue.batches[0].state == "bisecting"
    assert queue.batches[0].finished_at is None
    for entry in queue.entries:
        assert (entry.state, entry.failure_reason) == ("bisecting", "red_batch")
        assert entry.failed_tests == ["tests/a.py::t"]
        assert "needs-owner" not in entry.labels
        assert ("bisecting", "batch red; searching for the culprit") in [
            (event.state, event.note) for event in entry.events]


def test_red_alone_fails_with_tests(tmp_path):
    rig = Rig(tmp_path, [ready()], batch_cap=1)
    rig.tick()
    reply(rig, "done", exit=1, failed_tests=["tests/a.py::t", "bad id; rm"], duration_s=9)
    rig.tick(10)
    entry = rig.queue().entries[0]
    assert (entry.state, entry.failure_reason) == ("failed", "suite_red")
    assert entry.failed_tests == ["tests/a.py::t"]


def test_starting_suite_null_is_not_a_heartbeat(tmp_path):
    rig = started(tmp_path)
    rig.pro.replies["status"] = {"ok": True, "kind": "ok", "verb": "status", "suite": None,
                                 "lock": None}
    rig.tick(1)
    queue = rig.queue()
    assert queue.batches[0].state == "testing" and queue.stats.pro_reachable_at is None
    rig.tick(598)
    assert rig.queue().batches[0].state == "testing"
    rig.tick(2)
    assert rig.queue().batches[0].state == "cancelled"


def test_loss_cap_stops_rebuilding(tmp_path):
    rig = Rig(tmp_path, [ready()])
    reply(rig, "lost")
    for _ in range(3):
        assert rig.tick(10).started or rig.queue().batches
        rig.tick(10)
    entry = rig.queue().entries[0]
    assert (entry.attempts, entry.state, entry.failure_reason) == (3, "failed", "runner_lost")
    assert "needs-owner" in entry.labels
    opened = rig.git.calls.count("open_tree")
    rig.tick(10)
    assert rig.git.calls.count("open_tree") == opened
