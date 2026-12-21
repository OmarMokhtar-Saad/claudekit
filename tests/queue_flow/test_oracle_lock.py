"""Oracle lock: exclusive flock with a bounded wait, and the append-only audit log."""
from __future__ import annotations

import fcntl
import json
import os

import pytest

from claudekit.queue.oracle_lock import OracleBusy, audit, exclusive


class Clock:
    def __init__(self):
        self.t = 0.0

    def monotonic(self):
        return self.t

    def sleep(self, secs):
        self.t += secs


def _hold(tmp_path):
    fd = os.open(tmp_path / ".dispatch.lock", os.O_CREAT | os.O_RDWR, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    return fd


def test_exclusive_succeeds_when_free(tmp_path):
    clock = Clock()
    with exclusive(tmp_path, 5, clock.sleep, clock.monotonic):
        pass
    assert (tmp_path / ".dispatch.lock").exists()


def test_exclusive_raises_busy_after_wait(tmp_path):
    fd = _hold(tmp_path)
    clock = Clock()
    try:
        with pytest.raises(OracleBusy):
            with exclusive(tmp_path, 3, clock.sleep, clock.monotonic):
                pass
    finally:
        os.close(fd)
    assert clock.t >= 3


def test_exclusive_succeeds_once_released(tmp_path):
    fd = _hold(tmp_path)
    clock = Clock()

    def sleep(secs):
        clock.sleep(secs)
        os.close(fd)

    with exclusive(tmp_path, 30, sleep, clock.monotonic):
        pass


def test_audit_appends_valid_lines(tmp_path):
    assert audit(tmp_path, {"action": "restart", "outcome": "ok"})
    assert audit(tmp_path, {"action": "retry", "outcome": "refused"})
    lines = (tmp_path / "audit.log").read_text().splitlines()
    assert [json.loads(x)["action"] for x in lines] == ["restart", "retry"]


def test_audit_never_raises(tmp_path, capsys):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    assert audit(blocker / "sub", {"a": 1}) is False
    assert "audit write failed" in capsys.readouterr().err
