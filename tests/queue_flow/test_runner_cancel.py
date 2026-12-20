"""Pro runner ``cancel``: the lease identity, never a bare pid, authorises a signal."""
from __future__ import annotations

import dataclasses
import signal

from claudekit.queue.runner_args import parse
from queue_flow.helpers.runner_fakes import BATCH, BATCH2, NONCE, SHA, make_runner


def started(tmp_path):
    rig = make_runner(tmp_path)
    rig.runner.handle(parse(f"start {BATCH} {SHA} {NONCE}"))
    return rig, rig.lock.read()


def cancel(rig, batch=BATCH):
    return rig.runner.handle(parse(f"cancel {batch}")).body


def test_matching_identity_kills_group_once(tmp_path):
    rig, lease = started(tmp_path)
    body = cancel(rig)
    assert body["state"] == "cancel_requested"
    assert rig.kill.calls == [(lease.pgid, signal.SIGTERM)]


def test_no_lease_is_idle(tmp_path):
    rig = make_runner(tmp_path)
    assert cancel(rig)["state"] == "idle" and rig.kill.calls == []


def test_other_batch_or_host_is_not_running(tmp_path):
    rig, _ = started(tmp_path)
    assert cancel(rig, BATCH2)["state"] == "not_running"
    rig.runner.d.lock = rig.make_lock("air")
    assert cancel(rig)["state"] == "not_running"
    assert rig.kill.calls == []


def test_expired_lease_not_signalled(tmp_path):
    rig, _ = started(tmp_path)
    rig.clock.advance(rig.cfg.lease_s + 1)
    body = cancel(rig)
    assert body["state"] == "not_signalled" and body["reason"] == "lease_expired"
    assert rig.kill.calls == []


def test_pid_reused_is_identity_mismatch_and_alerts(tmp_path):
    rig, lease = started(tmp_path)
    rig.pids.start_times[lease.pid] = "someone-else"
    body = cancel(rig)
    assert body["state"] == "not_signalled" and body["reason"] == "identity_mismatch"
    assert rig.kill.calls == []
    assert "cancel_identity_mismatch" in rig.cfg.log_path.read_text(encoding="utf-8")


def test_dead_pid_is_identity_mismatch(tmp_path):
    rig, lease = started(tmp_path)
    rig.pids.live.discard(lease.pid)
    body = cancel(rig)
    assert body["reason"] == "identity_mismatch" and rig.kill.calls == []


def test_missing_identity_fields_are_no_identity(tmp_path):
    rig = make_runner(tmp_path)
    rig.lock.acquire(BATCH, NONCE, "start", 4000, 120)  # no handover: pgid and proc_start null
    body = cancel(rig)
    assert body["reason"] == "no_identity" and rig.kill.calls == []


def test_proc_start_null_or_unreadable_is_no_identity(tmp_path):
    rig, lease = started(tmp_path)
    rig.pids.start_times[lease.pid] = None  # now unreadable
    assert cancel(rig)["reason"] == "no_identity"
    rig.lock._write(dataclasses.replace(lease, proc_start=None))
    assert cancel(rig)["reason"] == "no_identity"
    assert rig.kill.calls == []


def test_unreadable_lease_is_code_4(tmp_path):
    rig = make_runner(tmp_path)
    rig.cfg.lock_path.parent.mkdir(parents=True, exist_ok=True)
    rig.cfg.lock_path.write_text("not json", encoding="utf-8")
    reply = rig.runner.handle(parse(f"cancel {BATCH}"))
    assert reply.code == 4 and rig.kill.calls == []
