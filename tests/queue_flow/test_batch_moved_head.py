"""A red result on an old head says nothing about the new one: re-queue, charge nothing."""
from __future__ import annotations

from claudekit.queue import batch as bt
from claudekit.queue.checks import iso_utc
from claudekit.queue.handlers import enqueue
from claudekit.queue.schema_types import Batch, Queue
from tests.queue_flow.helpers.fakes import NOW, SHA, SHA2, enqueue_payload, make_entry

BID = "b-20261224-000001"
RED = ["tests/t.py::test_x"]


def rig(size=1):
    entries = [make_entry(pr=i + 1, state="testing", batch_id=BID) for i in range(size)]
    batch = Batch(id=BID, base_sha="c" * 40, staging_sha="d" * 40, state="testing",
                  members=[{"pr": e.pr, "head_sha": SHA} for e in entries],
                  nonce="0" * 32, started_at=iso_utc(NOW), worktree="")
    return Queue(repo="demo", entries=entries, batches=[batch]), batch, entries


def move(entry):
    entry.head_sha, entry.recheck = SHA2, True


def assert_requeued(entry):
    assert (entry.state, entry.attempts, entry.batch_id) == ("ready", 0, None)
    assert (entry.failure_reason, entry.failed_tests, entry.recheck) == (None, [], True)
    assert entry.events[-1].note == "batch red on an old head; re-queued at the new head"


def test_red_after_enqueue_of_a_new_head_requeues_without_charge():
    queue, batch, (entry,) = rig()
    enqueue(queue, enqueue_payload(1, SHA2), NOW)
    bt.apply_red(queue, batch, RED, NOW)
    assert_requeued(entry)
    assert batch.state == "cancelled"


def test_red_on_a_moved_head_does_not_fail_the_entry():
    queue, batch, (entry,) = rig()
    move(entry)
    bt.apply_red(queue, batch, RED, NOW)
    assert_requeued(entry)
    assert batch.state == "cancelled"


def test_red_with_one_of_two_members_moved_requeues_both():
    queue, batch, entries = rig(2)
    move(entries[1])
    bt.apply_red(queue, batch, RED, NOW)
    assert batch.state == "cancelled"
    assert [(e.state, e.attempts, e.failure_reason, e.batch_id) for e in entries] == [
        ("ready", 0, None, None)] * 2


def test_red_on_the_same_head_still_fails():
    queue, batch, (entry,) = rig()
    bt.apply_red(queue, batch, RED, NOW)
    assert batch.state == "red"
    assert (entry.state, entry.failure_reason, entry.failed_tests) == ("failed", "suite_red", RED)


def test_has_moved_member():
    queue, batch, entries = rig(2)
    assert not bt.has_moved_member(queue, batch)
    move(entries[1])
    assert bt.has_moved_member(queue, batch)
    for gone in ("merged", "removed"):
        entries[1].state = gone
        assert not bt.has_moved_member(queue, batch)
