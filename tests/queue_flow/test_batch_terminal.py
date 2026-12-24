"""Batch writers touch only live members; a gone (merged/removed) member is left alone."""
from __future__ import annotations

import pytest

from claudekit.queue import batch as bt
from claudekit.queue.checks import iso_utc
from claudekit.queue.schema_types import Batch, Queue
from tests.queue_flow.helpers.fakes import NOW, SHA, SHA2, make_entry

BID = "b-20261224-000001"
MAIN = "f" * 40
GONE = ("merged", "removed")


def rig(gone=None, **b_fields):
    """2-member batch: A live, B gone as ``gone`` (None: both live)."""
    a = make_entry(pr=1, state="testing", batch_id=BID)
    b = make_entry(pr=2, state=gone or "testing",
                   batch_id=None if gone == "merged" else BID)
    for name, value in b_fields.items():
        setattr(b, name, value)
    batch = Batch(id=BID, base_sha="c" * 40, staging_sha="d" * 40, state="testing",
                  members=[{"pr": 1, "head_sha": SHA}, {"pr": 2, "head_sha": SHA}],
                  nonce="0" * 32, started_at=iso_utc(NOW), worktree="")
    return Queue(repo="demo", entries=[a, b], batches=[batch]), batch, a, b


def snapshot(entry):
    return (entry.state, len(entry.events), entry.batch_id, list(entry.labels),
            entry.attempts, entry.failure_reason)


@pytest.mark.parametrize("gone", GONE)
@pytest.mark.parametrize("apply,state", [
    (lambda q, b: bt.apply_stale(q, b, NOW, "stale"), "ready"),
    (lambda q, b: bt.apply_lost(q, b, NOW), "ready"),
    (lambda q, b: bt.apply_busy(q, b, NOW), "ready"),
    (lambda q, b: bt.apply_green(q, b, NOW), "ready"),
    (lambda q, b: bt.apply_started(q, b, NOW), "testing"),
], ids=["stale", "lost", "busy", "green", "started"])
def test_writer_leaves_gone_member_alone(apply, state, gone):
    queue, batch, a, b = rig(gone)
    before = snapshot(b)
    apply(queue, batch)
    assert snapshot(b) == before
    assert (a.state, len(a.events), a.events[-1].state) == (state, 1, state)


@pytest.mark.parametrize("gone", GONE)
def test_red_with_gone_member_is_stale_not_red(gone):
    queue, batch, a, b = rig(gone)
    before = snapshot(b)
    bt.apply_red(queue, batch, ["tests/t.py::test_x"], NOW)
    assert batch.state == "cancelled"
    assert (a.state, a.failure_reason, a.failed_tests, a.attempts) == ("ready", None, [], 0)
    assert a.events[-1].note == "batch red with a gone member; rebuilt without it"
    assert snapshot(b) == before


def test_red_with_all_members_live_still_bisects():
    queue, batch, a, b = rig()
    bt.apply_red(queue, batch, [], NOW)
    assert batch.state == "bisecting"
    assert [(e.state, e.failure_reason) for e in (a, b)] == [("bisecting", "red_batch")] * 2


def test_landed_merges_removed_member_with_the_same_head():
    queue, batch, a, b = rig("removed")
    bt.apply_landed(queue, batch, MAIN, NOW)
    assert [(e.state, e.batch_id) for e in (a, b)] == [("merged", None)] * 2


def test_landed_adds_no_second_event_to_a_merged_member():
    queue, batch, a, b = rig("merged")
    before = snapshot(b)
    bt.apply_landed(queue, batch, MAIN, NOW)
    assert a.state == "merged" and snapshot(b) == before and b.merged_at is None


def test_landed_skips_a_member_re_enqueued_with_a_new_head():
    queue, batch, a, b = rig("removed", state="ready", batch_id=None, head_sha=SHA2)
    before = snapshot(b)
    bt.apply_landed(queue, batch, MAIN, NOW)
    assert a.state == "merged" and snapshot(b) == before and b.merged_at is None


@pytest.mark.parametrize("other", [None, "b-20261224-000002"])
def test_writer_leaves_member_owned_elsewhere_alone(other):
    queue, batch, a, b = rig(None, state="ready", batch_id=other)
    before = snapshot(b)
    bt.apply_green(queue, batch, NOW)
    assert snapshot(b) == before
    assert a.state == "ready"
