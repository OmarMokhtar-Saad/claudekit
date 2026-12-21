from __future__ import annotations

from datetime import timedelta

from claudekit.queue import batch as batch_mod
from claudekit.queue import dispatch_stats as ds
from claudekit.queue.checks import iso_utc
from claudekit.queue.schema_types import Batch, Queue
from tests.queue_flow.helpers.fakes import NOW, make_entry

BID = "b-20261220-000001"
SHA = "f" * 40


def rig(state="would_land", prs=(1, 2), ready_min=0):
    when = iso_utc(NOW - timedelta(minutes=ready_min))
    entries = [make_entry(pr=p, state="ready", batch_id=BID, ready_at=when) for p in prs]
    batch = Batch(id=BID, base_sha="c" * 40, staging_sha="d" * 40,
                  members=[{"pr": p, "head_sha": "a" * 40} for p in prs], state=state,
                  nonce="0" * 32, started_at=iso_utc(NOW), worktree="")
    return Queue(repo="demo", entries=entries, batches=[batch]), batch


def test_apply_stale_cancels_batch_and_frees_members():
    queue, batch = rig()
    batch_mod.apply_stale(queue, batch, NOW, "trunk moved, rebuild")
    assert batch.state == "cancelled" and batch.finished_at == iso_utc(NOW)
    for entry in queue.entries:
        assert entry.batch_id is None and entry.state == "ready"
        assert entry.events[-1].state == "ready"
        assert entry.events[-1].note == "trunk moved, rebuild"
    assert len(batch_mod.select(queue, (), 4)) == 2


def test_apply_landed_merges_members():
    queue, batch = rig()
    batch_mod.apply_landed(queue, batch, SHA, NOW)
    assert batch.state == "landed"
    for entry in queue.entries:
        assert entry.state == "merged" and entry.batch_id is None
        assert entry.merged_at == iso_utc(NOW)
        assert entry.events[-1].state == "merged"
        assert entry.events[-1].note == "landed fffffff on main"


def test_count_would_land_flags_waiting_member():
    queue, _ = rig(ready_min=30)
    ds.refresh(queue, NOW, [600], 60, None, 4)
    assert not queue.entries[0].over_20min and queue.stats.over_20min_total == 0
    ds.refresh(queue, NOW, [600], 60, None, 4, count_would_land=True)
    assert queue.entries[0].over_20min and queue.stats.over_20min_total == 2
