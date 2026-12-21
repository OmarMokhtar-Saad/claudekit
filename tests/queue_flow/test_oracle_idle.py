"""Oracle idleness and yielding: never start over real work, cancel when work arrives."""
from __future__ import annotations

import pytest

from tests.queue_flow.helpers.fakes import make_entry
from tests.queue_flow.helpers.oracle_rig import entry, make, step


def add_ready(rig):
    with rig.store.transaction("demo") as queue:
        queue.entries.append(make_entry(pr=900, head_sha="9" * 40, state="ready"))


def drop_ready(rig):
    with rig.store.transaction("demo") as queue:
        queue.entries = [e for e in queue.entries if e.pr != 900]


def running_status(rig, state="running"):
    e = entry(rig)
    rig.pro.set_status(e.run_id, {"kind": "ok", "suite": {
        "nonce": e.nonce, "sha": e.staging_sha, "state": state}})


@pytest.mark.parametrize("blocker", ["testing", "bisecting", "ready", "paused"])
def test_not_started_while_the_queue_is_busy(tmp_path, blocker):
    rig = make(tmp_path)
    if blocker == "ready":
        add_ready(rig)
    else:
        with rig.store.transaction("demo") as queue:
            if blocker == "paused":
                queue.paused = True
            else:
                queue.batches[0].state = blocker
    step(rig)
    assert rig.pro.started == []
    drop_ready(rig)
    with rig.store.transaction("demo") as queue:
        queue.paused = False
        queue.batches[0].state = "would_land"
    step(rig)
    assert len(rig.pro.started) == 1


def test_yield_holds_the_runner_until_the_run_ends(tmp_path):
    rig = make(tmp_path)
    step(rig)
    running_status(rig)
    add_ready(rig)
    step(rig)
    e = entry(rig)
    assert (e.state, e.yields) == ("yielding", 1)
    assert ("cancel", (e.run_id,)) in rig.pro.inner.calls
    assert rig.oracle.holds_runner("demo") is True
    rig.pro.finish(e.run_id, e.nonce, e.staging_sha, 143, cancelled=True)
    step(rig)
    e = entry(rig)
    assert (e.state, e.tries, e.yields) == ("pending", [], 1)
    assert rig.oracle.holds_runner("demo") is False


def test_cancel_is_resent_after_120_seconds(tmp_path):
    rig = make(tmp_path)
    step(rig)
    running_status(rig)
    add_ready(rig)
    step(rig)
    cancels = lambda: [c for c in rig.pro.inner.calls if c[0] == "cancel"]  # noqa: E731
    assert len(cancels()) == 1
    rig.advance(60)
    running_status(rig, "running")
    step(rig)
    assert len(cancels()) == 1
    rig.advance(61)
    running_status(rig, "running")
    step(rig)
    assert len(cancels()) == 2


def test_lost_while_yielding_is_free(tmp_path):
    rig = make(tmp_path)
    step(rig)
    running_status(rig)
    add_ready(rig)
    step(rig)
    running_status(rig, "lost")
    step(rig)
    e = entry(rig)
    assert (e.state, e.tries) == ("pending", [])


def test_green_while_yielding_is_a_match(tmp_path):
    rig = make(tmp_path)
    step(rig)
    running_status(rig)
    add_ready(rig)
    step(rig)
    e = entry(rig)
    rig.pro.finish(e.run_id, e.nonce, e.staging_sha, 0)
    step(rig)
    assert entry(rig).state == "match"


def test_next_start_after_a_yield_uses_a_new_id_and_nonce(tmp_path):
    rig = make(tmp_path)
    step(rig)
    first = entry(rig)
    running_status(rig)
    add_ready(rig)
    step(rig)
    rig.pro.finish(first.run_id, first.nonce, first.staging_sha, 143, cancelled=True)
    drop_ready(rig)
    step(rig)
    second = entry(rig)
    assert second.state == "running" and second.attempts == 2
    assert (second.run_id, second.nonce) != (first.run_id, first.nonce)
    assert second.run_ids == [first.run_id, second.run_id]


def test_two_pending_entries_run_one_at_a_time_oldest_first(tmp_path):
    rig = make(tmp_path, ("b-20261220-aaaaaa", "b-20261220-bbbbbb"))
    with rig.store.transaction("demo") as queue:
        queue.batches[1].finished_at = "2026-12-20T11:55:00Z"
    step(rig)
    assert [e.state for e in rig.journal.load("demo").entries] == ["running", "pending"]
    step(rig)
    assert [e.state for e in rig.journal.load("demo").entries] == ["running", "pending"]
    e = entry(rig)
    rig.pro.finish(e.run_id, e.nonce, e.staging_sha, 0)
    step(rig)
    assert [e.state for e in rig.journal.load("demo").entries] == ["match", "running"]
