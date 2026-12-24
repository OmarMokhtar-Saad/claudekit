from __future__ import annotations

import fcntl
import os
from datetime import timedelta

import pytest

from claudekit.queue import alerts
from claudekit.queue.checks import iso_utc
from claudekit.queue.pro_client import ProUnreachable
from tests.queue_flow.helpers.dispatch_fakes import Rig
from tests.queue_flow.helpers.fakes import make_entry


def ready(pr=1):
    return make_entry(pr=pr, state="ready", ready_at="2026-12-20T11:00:00Z")


def store_lock_free(rig):
    fd = os.open(rig.cfg.state_dir / ".lock", os.O_CREAT | os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)  # raises if a transaction is open
    finally:
        os.close(fd)


def test_busy_runner_cancels_batch_without_owner_label(tmp_path):
    rig = Rig(tmp_path, [ready()])
    rig.pro.replies["start"] = {"ok": False, "kind": "busy"}
    rig.tick()
    queue = rig.queue()
    assert queue.batches[0].state == "cancelled"
    entry = queue.entries[0]
    assert (entry.state, entry.batch_id, entry.labels) == ("ready", None, [])


@pytest.mark.parametrize("answers", [True, False])
def test_started_batch_is_not_pro_unreachable(tmp_path, answers):
    rig = Rig(tmp_path, [ready()])
    stale = iso_utc(rig.clock.moment - timedelta(seconds=rig.cfg.heartbeat_s + 60))
    with rig.store.transaction("demo") as queue:
        queue.stats.pro_reachable_at = stale

    def lost(*args):
        raise ProUnreachable("start")

    if not answers:
        rig.pro.replies["start"] = lost  # type: ignore[assignment]
    notes = rig.tick().notes
    assert ("start_unreachable" in notes) is not answers
    queue, now = rig.queue(), rig.clock.moment
    assert queue.stats.pro_reachable_at == stale  # a start is not a heartbeat
    if answers:
        reason = alerts.reason_for(queue, queue.entries[0], now, rig.cfg.heartbeat_s)
        assert reason != "pro_unreachable"


def test_paused_queue_starts_no_batch(tmp_path):
    rig = Rig(tmp_path, [ready()])
    rig.pause()
    rig.tick()
    assert rig.queue().batches == [] and "open_tree" not in rig.git.calls


def test_second_dispatcher_exits_untouched(tmp_path):
    rig = Rig(tmp_path, [ready()])
    before = (rig.cfg.state_dir / "demo.json").read_bytes()
    fd = os.open(rig.cfg.state_dir / ".dispatch.lock", os.O_CREAT | os.O_RDWR)
    fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        report = rig.tick()
    finally:
        os.close(fd)
    assert report.status == "locked"
    assert (rig.cfg.state_dir / "demo.json").read_bytes() == before and rig.git.calls == []


def test_no_transaction_open_during_io(tmp_path):
    rig = Rig(tmp_path, [make_entry(pr=1), ready(2)])
    seen = []
    rig.git.on_call = lambda name: (store_lock_free(rig), seen.append(name))

    def pro_start(*args):
        store_lock_free(rig)
        seen.append("start")
        return {"ok": True, "kind": "ok"}

    def pro_status(*args):
        store_lock_free(rig)
        seen.append("status")
        return {"ok": True, "kind": "ok", "suite": None}

    rig.pro.replies.update(start=pro_start, status=pro_status)
    rig.tick()
    rig.tick(5)
    assert {"fetch_pr 1", "start", "status"} <= set(seen)


def test_no_token_in_output_or_calls(tmp_path, capsys):
    rig = Rig(tmp_path, [ready()])
    rig.tick()
    out = capsys.readouterr()
    assert out.out == "" and out.err == ""
    assert "token" not in repr(rig.pro.calls).lower() and "GH_TOKEN" not in repr(rig.git.calls)


def test_positions_and_etas_in_file(tmp_path):
    rig = Rig(tmp_path, [ready(1), ready(2)], seed_suite_s=600, setup_s=60, batch_cap=1)
    rig.pause()
    rig.tick()
    first, second = rig.queue().entries
    assert (first.position, first.eta_s) == (1, 660)
    assert (second.position, second.eta_s) == (2, 1320)
    assert rig.queue().stats.median_suite_s == 600


def test_truncated_forge_list_changes_only_last_tick(tmp_path):
    rig = Rig(tmp_path, [make_entry(pr=1), ready(2)])
    rig.forge.fail = True
    before = rig.queue()
    report = rig.tick()
    after = rig.queue()
    assert report.status == "forge_error:pr_list_truncated" and report.promoted == []
    assert after.stats.last_tick_at is not None
    after.stats.last_tick_at = before.stats.last_tick_at
    assert after == before
