"""The worker waits for a test slot, runs niced under it and leaves the wait out."""
from __future__ import annotations

import fcntl
import os
from dataclasses import replace

from claudekit.queue import runner_slot
from queue_flow.helpers.retry_rig import retries, retry_rig, run_retry

NICE = ["nice", "-n", "15"]


class Busy:
    """Two slots held by someone else; released when the wait reaches ``after`` sleeps."""

    def __init__(self, tmp_path, rig, after, gap=0):
        folder = tmp_path / "slots"
        folder.mkdir()
        self.fds = []
        for name in ("slot-1", "slot-2"):
            (folder / name).write_text("", encoding="utf-8")
            fd = os.open(str(folder / name), os.O_RDWR)
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.fds.append(fd)
        rig.cfg = replace(rig.cfg, slot_dir=str(folder))
        self.folder, self.rig, self.after, self.gap = str(folder), rig, after, gap
        self.waited, self.spawned, self.renewed = 0, set(), 0
        real = rig.lock.renew

        def renew(*args):
            self.renewed += bool(self.fds)
            return real(*args)

        rig.lock.renew = renew

    def sleep(self, seconds):
        self.rig.clock.advance(seconds)
        if not self.fds:
            return
        self.waited += 1
        assert self.waited <= self.after, "the wait never ended"
        self.spawned.update(c["argv"][0] for c in self.rig.spawn.calls)
        if self.waited == 1:
            self.rig.clock.advance(self.gap)  # the Mac slept
        if self.waited == self.after:
            while self.fds:
                os.close(self.fds.pop())


def spawned_runs(rig):
    return [c for c in rig.spawn.calls if c["argv"][0] != "caffeinate"]


def test_wait_then_niced_run_and_duration_without_the_wait(tmp_path):
    rig, job = retry_rig(tmp_path, p1=(None, None, None, 1), retry=(1,))
    busy = Busy(tmp_path, rig, after=200)  # longer than the 60 s suite budget
    body = run_retry(rig, job, sleep=busy.sleep)
    assert busy.spawned == {"caffeinate"} and busy.renewed >= 10
    assert body["exit"] == 1 and body["timed_out"] is False
    assert body["duration_s"] == 3
    ran = spawned_runs(rig)
    assert len(retries(rig)) == 1 and len(ran) == 2
    for call in ran:
        assert call["argv"][:3] == NICE
        marker = call["env"]["TEST_SLOT_HELD"]
        assert marker.rsplit(":", 1)[0] == os.path.realpath(busy.folder + "/slot-1")
        assert call["env"]["TEST_SLOT_DIR"] == busy.folder
    again = runner_slot.try_take(busy.folder)
    assert again and again[1].endswith("slot-1")  # the worker let go
    runner_slot.release(again)


def test_sleep_during_the_wait_is_not_a_suspended_run(tmp_path):
    rig, job = retry_rig(tmp_path, p1=(None, None, None, 1), retry=(1,))
    busy = Busy(tmp_path, rig, after=5, gap=600)
    body = run_retry(rig, job, sleep=busy.sleep)
    assert len(retries(rig)) == 1
    assert body["exit"] == 1 and "suspended" not in body and "infra_fault" not in body
    assert body["duration_s"] == 3


def test_cancel_during_the_wait_spawns_no_test(tmp_path):
    rig, job = retry_rig(tmp_path)
    busy = Busy(tmp_path, rig, after=50)
    body = run_retry(rig, job, cancelled=lambda: busy.waited >= 3, sleep=busy.sleep)
    assert body["exit"] == 143 and body["cancelled"] is True and body["duration_s"] == 0
    assert spawned_runs(rig) == [] and rig.lock.read() is None


def test_slot_is_released_when_the_suite_blows_up(tmp_path):
    rig, job = retry_rig(tmp_path)
    busy = Busy(tmp_path, rig, after=2)

    def boom(argv, *rest):
        if argv[0] == "nice":
            raise RuntimeError("boom")
        return rig.spawn(argv, *rest)

    assert run_retry(rig, job, sleep=busy.sleep, spawn=boom)["exit"] == 125
    again = runner_slot.try_take(busy.folder)
    assert again
    runner_slot.release(again)


def test_no_slot_files_runs_as_before(tmp_path):
    rig, job = retry_rig(tmp_path)
    rig.cfg = replace(rig.cfg, slot_dir=str(tmp_path / "none"))
    run_retry(rig, job)
    for call in spawned_runs(rig):
        assert call["argv"][0] != "nice" and "TEST_SLOT_HELD" not in call["env"]
