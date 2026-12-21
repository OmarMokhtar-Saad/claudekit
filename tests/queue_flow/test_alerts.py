from __future__ import annotations

from datetime import timedelta

from claudekit.queue import alerts
from claudekit.queue.batch import NEEDS_OWNER
from claudekit.queue.checks import iso_utc
from claudekit.queue.schema_types import Batch, Queue
from tests.queue_flow.helpers.fakes import NOW, make_entry

BID = "b-20261220-000001"
HB = 600


def mk_batch(state):
    return Batch(id=BID, base_sha="c" * 40, staging_sha="d" * 40,
                 members=[{"pr": 1, "head_sha": "a" * 40}], state=state, nonce="0" * 32,
                 started_at=iso_utc(NOW), worktree="")


def slow_queue(**entry_kw):
    entry = make_entry(state="ready", over_20min=True, **entry_kw)
    return Queue(repo="demo", entries=[entry]), entry


def notes(entry):
    return [e.note for e in entry.events]


def test_not_over_20_min_adds_nothing():
    queue, entry = slow_queue()
    entry.over_20min = False
    assert alerts.apply(queue, NOW, HB) == 0
    assert entry.events == []


def test_each_reason_adds_one_event():
    queue, entry = slow_queue()
    assert alerts.reason_for(queue, entry, NOW, HB) == "waiting_for_suite"
    assert alerts.apply(queue, NOW, HB) == 1
    assert notes(entry) == ["over 20 min: waiting_for_suite"]
    assert entry.state == "ready"

    queue, entry = slow_queue()
    queue.paused = True
    alerts.apply(queue, NOW, HB)
    assert notes(entry) == ["over 20 min: paused"]

    queue, entry = slow_queue(failure_reason="suite_red")
    alerts.apply(queue, NOW, HB)
    assert notes(entry) == ["over 20 min: red"]

    queue, entry = slow_queue(batch_id=BID)
    queue.batches.append(mk_batch("bisecting"))
    assert alerts.reason_for(queue, entry, NOW, HB) == "red"

    queue, entry = slow_queue()
    queue.stats.pro_reachable_at = iso_utc(NOW - timedelta(seconds=HB + 1))
    alerts.apply(queue, NOW, HB)
    assert notes(entry) == ["over 20 min: pro_unreachable"]


def test_fresh_pro_heartbeat_is_not_unreachable():
    queue, entry = slow_queue()
    queue.stats.pro_reachable_at = iso_utc(NOW - timedelta(seconds=HB - 1))
    assert alerts.reason_for(queue, entry, NOW, HB) == "waiting_for_suite"


def test_same_reason_no_spam_and_change_adds_one():
    queue, entry = slow_queue()
    alerts.apply(queue, NOW, HB)
    assert alerts.apply(queue, NOW, HB) == 0
    queue.paused = True
    assert alerts.apply(queue, NOW, HB) == 1
    assert notes(entry) == ["over 20 min: waiting_for_suite", "over 20 min: paused"]


def test_other_events_between_do_not_repeat_the_alert():
    queue, entry = slow_queue()
    alerts.apply(queue, NOW, HB)
    alerts.append_event(queue, entry, entry.state, "bisect step 2", NOW)
    assert alerts.apply(queue, NOW, HB) == 0
    assert notes(entry) == ["over 20 min: waiting_for_suite", "bisect step 2"]


def test_terminal_entry_is_skipped():
    queue, entry = slow_queue()
    entry.state = "merged"
    assert alerts.apply(queue, NOW, HB) == 0


def would_land_queue(repo):
    entry = make_entry(state="ready", batch_id=BID)
    return Queue(repo=repo, entries=[entry], batches=[mk_batch("would_land")]), entry


def test_ready_for_merge_once_with_label():
    queue, entry = would_land_queue("demo")
    assert alerts.ready_for_merge(queue, NOW, landable=False) == 1
    assert notes(entry) == ["green, ready for your merge"]
    assert entry.labels == [NEEDS_OWNER]
    assert alerts.ready_for_merge(queue, NOW, landable=False) == 0
    assert len(entry.events) == 1


def test_ready_for_merge_skipped_when_label_present():
    queue, entry = would_land_queue("demo")
    entry.labels.append(NEEDS_OWNER)
    assert alerts.ready_for_merge(queue, NOW, landable=False) == 0
    assert entry.events == []


def test_ready_for_merge_skipped_for_landable_repo_and_other_states():
    queue, entry = would_land_queue("claudekit")
    assert alerts.ready_for_merge(queue, NOW, landable=True) == 0
    queue, entry = would_land_queue("demo")
    queue.batches[0].state = "green"
    assert alerts.ready_for_merge(queue, NOW, landable=False) == 0
    assert entry.labels == []
