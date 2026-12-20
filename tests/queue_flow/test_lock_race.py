"""SuiteLock under contention: one winner, and the guard timeout."""
from __future__ import annotations

import fcntl
import os
import threading
from pathlib import Path
from typing import List

import pytest

from claudekit.queue.lock import LockGuardTimeout, SuiteLock
from queue_flow.helpers.runner_fakes import Clock, PidTable

THREADS = 8
BATCH, NONCE = "b-20261220-abcdef", "c" * 32


def _make(path: Path, pids: PidTable, guard_timeout_s: float = 5.0) -> SuiteLock:
    return SuiteLock(path, Clock(), "pro", pids.alive, pids.start, guard_timeout_s=guard_timeout_s)


def test_eight_threads_one_winner(tmp_path: Path) -> None:
    path, pids = tmp_path / "suite.lock", PidTable()
    barrier = threading.Barrier(THREADS)
    results: List[str] = []
    errors: List[BaseException] = []
    mutex = threading.Lock()

    def worker(i: int) -> None:
        try:
            lock = _make(path, pids)  # own SuiteLock, so its own guard fd (flock is per open file)
            barrier.wait(timeout=10)
            res = lock.acquire(f"b-20261220-00000{i}", f"{i:032d}", "start", 4000 + i, 120)
            with mutex:
                results.append(res.status)
        except BaseException as exc:  # surface thread failures in the main thread
            with mutex:
                errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(THREADS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20)
    assert not errors
    assert sorted(results) == ["acquired"] + ["busy"] * (THREADS - 1)


def test_guard_timeout(tmp_path: Path) -> None:
    path, pids = tmp_path / "suite.lock", PidTable()
    holder = _make(path, pids)
    fd = os.open(str(holder.guard_path), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        contender = _make(path, pids, guard_timeout_s=0.2)
        with pytest.raises(LockGuardTimeout):
            contender.acquire(BATCH, NONCE, "start", 4000, 120)
    finally:
        os.close(fd)
    assert _make(path, pids).acquire(BATCH, NONCE, "start", 4000, 120).status == "acquired"
