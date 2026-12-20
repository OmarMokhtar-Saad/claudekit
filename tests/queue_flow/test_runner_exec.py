"""real_exec and real_spawn against real (harmless) child processes."""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from claudekit.cli.queue.runner import real_exec, real_spawn

CHILD = (
    "import os, subprocess, sys, time\n"
    "g = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
    "open(sys.argv[1], 'w').write(str(os.getpid()) + ' ' + str(g.pid))\n"
    "time.sleep(60)\n"
)


def test_real_exec_runs_and_captures() -> None:
    res = real_exec([sys.executable, "-c", "print(1)"], None, 10.0)
    assert res.returncode == 0 and res.stdout.strip() == "1"


def test_real_exec_argv_never_a_shell(tmp_path: Path) -> None:
    res = real_exec([sys.executable, "-c", "import sys; print(sys.argv[1])", "; touch X"], tmp_path, 10.0)
    assert res.stdout.strip() == "; touch X"
    assert not (tmp_path / "X").exists()


def test_real_exec_timeout_reaps_child_and_group(tmp_path: Path) -> None:
    pidfile = tmp_path / "pids"
    res = real_exec([sys.executable, "-c", CHILD, str(pidfile)], None, 1.5)
    assert res.returncode == 124
    child, grand = (int(x) for x in pidfile.read_text(encoding="utf-8").split())
    # already reaped: a live child would give (0, 0), a zombie (pid, status)
    with pytest.raises(ChildProcessError):
        os.waitpid(child, os.WNOHANG)
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        try:
            os.kill(grand, 0)
        except ProcessLookupError:
            return
        time.sleep(0.05)
    pytest.fail("grandchild still alive after the group kill")


def test_real_exec_timeout_plain_sleeper() -> None:
    start = time.monotonic()
    res = real_exec([sys.executable, "-c", "import time; time.sleep(30)"], None, 0.5)
    assert res.returncode == 124 and time.monotonic() - start < 10


def test_real_spawn_new_group_and_log(tmp_path: Path) -> None:
    log = tmp_path / "out.log"
    proc = real_spawn([sys.executable, "-c", "print('hello')"], tmp_path, {"PATH": os.environ["PATH"]}, log)
    try:
        assert os.getpgid(proc.pid) == proc.pid != os.getpgrp()
        deadline = time.monotonic() + 10
        while proc.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert proc.poll() == 0
        assert log.read_text(encoding="utf-8").strip() == "hello"
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, 9)
            os.waitpid(proc.pid, 0)


def test_real_spawn_missing_binary_raises(tmp_path: Path) -> None:
    with pytest.raises(OSError):
        real_spawn(["/nonexistent/ck-binary"], tmp_path, {}, None)


def test_real_spawn_child_exits_cleanly() -> None:
    proc = real_spawn([sys.executable, "-c", "pass"], None, {"PATH": os.environ["PATH"]}, None)
    deadline = time.monotonic() + 10
    while proc.poll() is None and time.monotonic() < deadline:
        time.sleep(0.05)
    assert proc.poll() == 0
    assert subprocess.run(["ps", "-o", "stat=", "-p", str(proc.pid)],
                          capture_output=True, text=True).stdout.strip() == ""
