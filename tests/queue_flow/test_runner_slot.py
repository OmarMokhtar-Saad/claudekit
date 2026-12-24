"""Test slots in the Pro runner: config key, taking a slot, waiting for one, the marker."""
from __future__ import annotations

import fcntl
import json
import os
import subprocess

import pytest

from claudekit.queue import runner_config, runner_slot
from claudekit.queue.runner_passes import PassEnv
from queue_flow.helpers.runner_fakes import make_runner


def slots(tmp_path, *names):
    folder = tmp_path / "slots"
    folder.mkdir(exist_ok=True)
    for name in names:
        (folder / name).write_text("", encoding="utf-8")
    return str(folder)


def hold(folder, name):
    fd = os.open(os.path.join(folder, name), os.O_RDWR)
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    return fd


class Wait:
    """A PassEnv on a fake clock; ``on_sleep(seconds_so_far)`` acts during the wait."""

    def __init__(self, tmp_path, on_sleep=lambda t: None, renews=True, cancel_at=None):
        self.now, self.renewed, self.notes = 0, [], []
        self.on_sleep, self.renews, self.cancel_at = on_sleep, renews, cancel_at
        self.env = PassEnv(start=None, kill=None, renew=self.renew, clock=lambda: self.now,
                           sleep=self.sleep,
                           cancelled=lambda: cancel_at is not None and self.now >= cancel_at,
                           budget_s=60, renew_s=10, log_path=tmp_path / "log", fault_exit=125,
                           note=self.notes.append)

    def renew(self):
        self.renewed.append(self.now)
        return self.renews

    def sleep(self, seconds):
        self.now += seconds
        assert self.now < 10000, "the wait never ended"
        self.on_sleep(self.now)


@pytest.mark.parametrize("folder", ["", "missing", "empty"])
def test_no_slot_files_means_off(tmp_path, monkeypatch, folder):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "slot-in-cwd").write_text("", encoding="utf-8")  # "" must not mean "."
    (tmp_path / "empty").mkdir()
    wait = Wait(tmp_path)
    path = str(tmp_path / folder) if folder else ""
    assert runner_slot.wait_for_slot(path, wait.env) == (None, None)
    assert wait.now == 0 and runner_slot.child_env(path, None) == {}


def test_free_slot_is_locked_and_records_the_holder(tmp_path):
    folder = slots(tmp_path, "slot-1")
    stop, held = runner_slot.wait_for_slot(folder, Wait(tmp_path).env)
    assert stop is None and held[1] == os.path.realpath(os.path.join(folder, "slot-1"))
    assert os.get_inheritable(held[0]) is False
    record = json.loads((tmp_path / "slots" / "slot-1").read_text(encoding="utf-8"))
    assert sorted(record) == ["command", "cwd", "pid", "started", "token"]
    assert record["pid"] == os.getpid() and len(record["token"]) == 32
    env = runner_slot.child_env(folder, held)
    assert env == {"TEST_SLOT_DIR": folder, "TEST_SLOT_HELD": f"{held[1]}:{record['token']}"}
    assert runner_slot.try_take(folder) is None
    runner_slot.release(held)
    again = runner_slot.try_take(folder)
    assert again and runner_slot.child_env(folder, again) != env  # new token per hold
    runner_slot.release(again)


def test_second_slot_is_taken_when_the_first_is_busy(tmp_path):
    folder = slots(tmp_path, "slot-1", "slot-2")
    other = hold(folder, "slot-1")
    held = runner_slot.try_take(folder)
    assert held[1].endswith("slot-2")
    runner_slot.release(held)
    os.close(other)


def test_busy_then_free_waits_and_renews(tmp_path):
    folder = slots(tmp_path, "slot-1")
    other = hold(folder, "slot-1")
    wait = Wait(tmp_path, on_sleep=lambda t: os.close(other) if t == 35 else None)
    stop, held = runner_slot.wait_for_slot(folder, wait.env)
    assert stop is None and held and wait.now == 35
    assert wait.renewed == [10, 20, 30] and wait.notes == []
    runner_slot.release(held)


@pytest.mark.parametrize("kwargs,stop", [({"cancel_at": 5}, "cancel"),
                                         ({"renews": False}, "lost")])
def test_wait_ends_on_cancel_or_lost_lease(tmp_path, kwargs, stop):
    folder = slots(tmp_path, "slot-1")
    other = hold(folder, "slot-1")
    assert runner_slot.wait_for_slot(folder, Wait(tmp_path, **kwargs).env) == (stop, None)
    os.close(other)


def test_one_alert_after_thirty_minutes(tmp_path):
    folder = slots(tmp_path, "slot-1")
    other = hold(folder, "slot-1")
    wait = Wait(tmp_path, cancel_at=4000)
    runner_slot.wait_for_slot(folder, wait.env)
    assert wait.notes == ["test slot: still waiting after 30 minutes"]
    os.close(other)


def test_config_key(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert make_runner(tmp_path).cfg.slot_dir == ""
    assert make_runner(tmp_path, slot_dir="~/s").cfg.slot_dir == str(tmp_path / "s")
    for bad in ("relative/dir", 3, None):
        with pytest.raises(runner_config.ConfigError):
            make_runner(tmp_path, slot_dir=bad)


@pytest.mark.skipif(not os.environ.get("TEST_SLOT"), reason="TEST_SLOT is not set")
def test_the_tool_accepts_the_runners_marker(tmp_path):
    folder = slots(tmp_path, "slot-1")
    held = runner_slot.try_take(folder)
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path),
           **runner_slot.child_env(folder, held)}

    def held_exit():
        return subprocess.run([os.environ["TEST_SLOT"], "held"], env=env, timeout=30).returncode

    assert held_exit() == 0
    runner_slot.release(held)
    assert held_exit() == 1
