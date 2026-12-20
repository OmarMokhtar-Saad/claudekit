from __future__ import annotations

from datetime import timedelta

from claudekit.queue import dispatch_stats as ds
from claudekit.queue.checks import iso_utc
from claudekit.queue.schema_types import Batch, Queue
from tests.queue_flow.helpers.fakes import NOW, make_entry

S, U = 600, 60
BID = "b-20261220-000001"


def ready(pr, minutes_ago, **kw):
    when = iso_utc(NOW - timedelta(minutes=minutes_ago))
    return make_entry(pr=pr, state="ready", ready_at=when, **kw)


def batch(state, started=NOW):
    return Batch(id=BID, base_sha="c" * 40, staging_sha="d" * 40,
                 members=[{"pr": 1, "head_sha": "a" * 40}], state=state, nonce="0" * 32,
                 started_at=iso_utc(started), worktree="")


def would_land_queue():
    entries = [ready(1, 30, batch_id=BID), ready(2, 5), ready(3, 4)]
    return Queue(repo="demo", entries=entries, batches=[batch("would_land")])


def test_would_land_member_is_not_waiting_nor_counted():
    queue = would_land_queue()
    for _tick in range(3):
        ds.refresh(queue, NOW, [S], U, None, 4)
    member, a, b = queue.entries
    assert (member.position, member.eta_s, member.over_20min) == (None, None, False)
    assert (a.position, a.eta_s, b.position, b.eta_s) == (1, 660, 2, 660)
    assert queue.stats.over_20min_total == 0


def test_waiting_entry_crossing_20_min_counts_once():
    queue = Queue(repo="demo", entries=[ready(2, 21)])
    ds.refresh(queue, NOW, [S], U, None, 4)
    ds.refresh(queue, NOW + timedelta(seconds=60), [S], U, None, 4)
    assert queue.entries[0].over_20min and queue.stats.over_20min_total == 1


def test_stats_block_and_median():
    queue = would_land_queue()
    ds.refresh(queue, NOW, [100, 300, 200], 5, 999, 4)
    assert queue.stats.median_suite_s == 200 and queue.stats.setup_s == 5
    assert queue.stats.last_tick_at == queue.stats.mirror_at == iso_utc(NOW)
    assert queue.stats.batches_total == 1
    ds.refresh(queue, NOW, [], 5, 999, 4)
    assert queue.stats.median_suite_s == 999


def test_active_batch_members_first_with_eta():
    entries = [ready(1, 9, batch_id=BID), ready(2, 5)]
    entries[0].state = "testing"
    started = NOW - timedelta(seconds=200)
    queue = Queue(repo="demo", entries=entries, batches=[batch("testing", started)])
    ds.refresh(queue, NOW, [S], U, None, 4)
    assert (entries[0].position, entries[0].eta_s) == (1, 460)
    assert (entries[1].position, entries[1].eta_s) == (2, 460 + 660)


def test_sidecar_roundtrip_and_corruption(tmp_path):
    assert ds.load_times(tmp_path) == []
    for n in range(25):
        ds.record_time(tmp_path, n)
    assert ds.load_times(tmp_path) == list(range(5, 25))
    (tmp_path / ds.SIDECAR).write_text("{not json")
    assert ds.load_times(tmp_path) == []
    ds.record_time(tmp_path, 7)
    assert ds.load_times(tmp_path) == [7]
    (tmp_path / ds.SIDECAR).write_text('{"a": 1}')
    assert ds.load_times(tmp_path) == []
