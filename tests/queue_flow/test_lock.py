"""SuiteLock lease rules, single-threaded."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from claudekit.queue.lock import Identity, SuiteLock, lease_from_json
from queue_flow.helpers.runner_fakes import BATCH, BATCH2, NONCE, NONCE2, Clock, PidTable

LEASE = 120
GRACE = 60


class Env:
    def __init__(self, tmp_path: Path) -> None:
        self.clock, self.pids = Clock(), PidTable()
        self.path = tmp_path / "suite.lock"

    def lock(self, host: str = "pro") -> SuiteLock:
        return SuiteLock(self.path, self.clock, host, self.pids.alive, self.pids.start,
                         stale_grace_s=GRACE)

    def stale(self) -> None:
        self.clock.advance(LEASE + GRACE + 1)


@pytest.fixture()
def env(tmp_path: Path) -> Env:
    return Env(tmp_path)


def take(lock: SuiteLock, batch: str = BATCH, nonce: str = NONCE, pid: int = 4000):
    return lock.acquire(batch, nonce, "start", pid, LEASE)


def rival(env: Env, host: str = "pro"):
    return take(env.lock(host), BATCH2, NONCE2, 4001)


def test_free_acquired(env: Env) -> None:
    assert take(env.lock()).status == "acquired"


def test_live_holder_busy(env: Env) -> None:
    take(env.lock())
    res = rival(env)
    assert res.status == "busy" and res.holder.batch_id == BATCH


def test_lease_expired_pid_alive_busy(env: Env) -> None:
    take(env.lock())
    env.stale()
    assert rival(env).status == "busy"


def test_pid_dead_inside_grace_busy(env: Env) -> None:
    take(env.lock())
    env.pids.live.clear()
    env.clock.advance(LEASE + GRACE - 5)
    assert rival(env).status == "busy"


def test_taken_over_with_alert(env: Env) -> None:
    take(env.lock())
    env.pids.live.clear()
    env.stale()
    res = rival(env)
    assert res.status == "taken_over" and BATCH in res.alert and "pid 4000" in res.alert
    assert env.lock().read().batch_id == BATCH2


def test_different_host_busy(env: Env) -> None:
    take(env.lock("other"))
    env.pids.live.clear()
    env.stale()
    assert rival(env).status == "busy"


_HEAD = '{"version":1,"batch_id":"b","nonce":"n","kind":"start","host":"h",'


@pytest.mark.parametrize("text", [
    "{not json", "[]",
    _HEAD + '"pid":0,"lease_until":"2026-12-20T12:00:00Z","started_at":"x"}',
    _HEAD + '"pid":5,"lease_until":"yesterday","started_at":"x"}',
])
def test_corrupt_lease_unreadable(env: Env, text: str) -> None:
    env.path.write_text(text, encoding="utf-8")
    assert take(env.lock()).status == "unreadable"
    assert env.path.read_text(encoding="utf-8") == text


def test_same_batch_holder_alive(env: Env) -> None:
    take(env.lock())
    assert take(env.lock()).status == "same"


def test_same_batch_dead_no_pgid_reacquired(env: Env) -> None:
    take(env.lock())
    env.pids.live.clear()
    assert take(env.lock(), pid=4002).status == "acquired"
    assert env.lock().read().pid == 4002


def test_same_batch_dead_pgid_set_lost_file_unchanged(env: Env) -> None:
    lock = env.lock()
    take(lock)
    assert lock.handover(BATCH, NONCE, Identity(5000, 5000, "s5000"))
    before = env.path.read_text(encoding="utf-8")
    env.pids.live.clear()
    assert take(lock, pid=4002).status == "lost"
    assert env.path.read_text(encoding="utf-8") == before


def _with_start(env: Env, started: str) -> None:
    take(env.lock())
    lease = lease_from_json(env.path.read_text(encoding="utf-8"))
    env.path.write_text(replace(lease, proc_start=started).to_json(), encoding="utf-8")


def test_pid_reuse_taken_over_after_grace(env: Env) -> None:
    _with_start(env, "old")
    env.pids.start_times[4000] = "new"
    env.stale()
    assert rival(env).status == "taken_over"


def test_pid_reuse_inside_grace_busy(env: Env) -> None:
    _with_start(env, "old")
    env.pids.start_times[4000] = "new"
    assert rival(env).status == "busy"


def test_proc_start_unreadable_alive_busy(env: Env) -> None:
    _with_start(env, "old")
    env.pids.start_times[4000] = None
    env.stale()
    assert rival(env).status == "busy"


def test_renew_extends_and_wrong_nonce(env: Env) -> None:
    lock = env.lock()
    take(lock)
    before = lock.read().lease_until
    env.clock.advance(30)
    assert lock.renew(BATCH, NONCE, LEASE)
    assert lock.read().lease_until > before
    assert not lock.renew(BATCH, NONCE2, LEASE)


def test_renew_false_after_takeover_and_deletion(env: Env) -> None:
    old = env.lock()
    take(old)
    env.pids.live.clear()
    env.stale()
    assert rival(env).status == "taken_over"
    assert not old.renew(BATCH, NONCE, LEASE)
    env.path.unlink()
    assert not env.lock().renew(BATCH2, NONCE2, LEASE)


def test_release_by_old_holder_keeps_new_lease(env: Env) -> None:
    old = env.lock()
    take(old)
    env.pids.live.clear()
    env.stale()
    rival(env)
    assert old.release(BATCH, NONCE) is False
    assert env.lock().read().batch_id == BATCH2
    assert env.lock().release(BATCH2, NONCE2) is True
    assert env.lock().read() is None


def test_handover_rewrites_identity(env: Env) -> None:
    lock = env.lock()
    take(lock)
    assert lock.handover(BATCH, NONCE, Identity(5000, 5001, "s"))
    lease = lock.read()
    assert (lease.pid, lease.pgid, lease.proc_start) == (5000, 5001, "s")
