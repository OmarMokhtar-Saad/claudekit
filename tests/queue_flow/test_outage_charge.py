"""The attempt charge behind a passing canary: lost and bisect paths, and who is eligible."""
from __future__ import annotations

import pytest

from claudekit.queue import batch as bt
from claudekit.queue import bisect_apply, outage
from claudekit.queue.schema_types import Batch, Queue
from tests.queue_flow.helpers.fakes import NOW, make_entry

NOTE = "runner check passed; attempt charged"
BID = "b-20261220-abc123"


def tripped(via="batch", **fields):
    entry = make_entry(**{"pr": 1, "state": "ready", **fields})
    queue = Queue("demo", entries=[entry])
    outage.trip(queue, NOW, "run lost", [{"pr": entry.pr, "head_sha": entry.head_sha}], via)
    return queue, entry


@pytest.mark.parametrize("via", ["batch", "bisect"])
def test_ready_suspect_is_charged_once_with_one_event(via):
    queue, entry = tripped(via)
    assert outage.canary_passed(queue, NOW) == [1]
    assert (entry.attempts, entry.state, queue.outage) == (1, "ready", None)
    assert [e.note for e in entry.events] == [NOTE]
    assert outage.canary_passed(queue, NOW) == [] and entry.attempts == 1


def test_batch_suspect_at_the_cap_fails_as_runner_lost():
    queue, entry = tripped(attempts=bt.LOST_CAP - 1)
    outage.canary_passed(queue, NOW)
    assert (entry.state, entry.failure_reason) == ("failed", "runner_lost")
    assert bt.NEEDS_OWNER in entry.labels


def test_bisect_suspect_uses_the_bisect_charge():
    queue, entry = tripped("bisect", attempts=bisect_apply.RED_CAP - 1)
    outage.canary_passed(queue, NOW)
    assert (entry.state, entry.failure_reason) == ("ready", None)
    assert entry.labels == [bt.NEEDS_OWNER] and entry.attempts == bisect_apply.RED_CAP


@pytest.mark.parametrize("field,value", [
    ("state", "queued"), ("state", "removed"), ("state", "failed"), ("state", "cancelled"),
    ("state", "merged"), ("head_sha", "f" * 40), ("batch_id", BID),
])
def test_ineligible_suspect_is_not_charged_or_revived(field, value):
    queue, entry = tripped()
    setattr(entry, field, value)
    before = entry.state
    assert outage.canary_passed(queue, NOW) == []
    assert (entry.attempts, entry.state, entry.events, queue.outage) == (0, before, [], None)


@pytest.mark.parametrize("paused", [False, True])
def test_recovery_never_changes_paused(paused):
    queue, _ = tripped()
    queue.paused = paused
    outage.canary_passed(queue, NOW)
    assert queue.paused is paused


def test_apply_lost_still_frees_and_charges_every_member():
    entries = [make_entry(pr=n, state="testing", batch_id=BID) for n in (1, 2)]
    batch = Batch(id=BID, base_sha="a" * 40, staging_sha="b" * 40, state="testing",
                  members=[{"pr": e.pr, "head_sha": e.head_sha} for e in entries],
                  nonce="c" * 32, started_at="2026-12-20T12:00:00Z", worktree="")
    bt.apply_lost(Queue("demo", entries=entries, batches=[batch]), batch, NOW)
    for entry in entries:
        assert (entry.state, entry.attempts, entry.batch_id) == ("ready", 1, None)
        assert entry.events[-1].note == "runner heartbeat lost, requeued"
