"""flake_triage.default_run kills the whole process group (timeout, SIGTERM, SIGHUP)."""

import os
import signal
import subprocess
import sys
import time

import pytest
from helpers_outcome import load_script

ft = load_script("flake_triage")
SCRIPT_PATH = ft.__file__
SPAWN = "sleep 60 & echo $! > {pid}; {tail}"

PARENT = """
import importlib.util, os, signal, sys
sys.path.insert(0, os.path.dirname({script!r}))
signal.signal(signal.SIGTERM, signal.SIG_DFL)
signal.signal(signal.SIGHUP, {hup})
spec = importlib.util.spec_from_file_location("ft_parent", {script!r})
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
mod.default_run(["sh", "-c", {cmd!r}], dict(os.environ), {timeout})
"""


def _wait_pid(path, secs=5.0):
    end = time.time() + secs
    while time.time() < end:
        if path.exists() and path.read_text().strip():
            return int(path.read_text().strip())
        time.sleep(0.05)
    raise AssertionError("pidfile never written")


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    stat = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True)
    return bool(stat.stdout.strip()) and not stat.stdout.strip().startswith("Z")  # zombie = dead


def _dead_within(pid, secs):
    end = time.time() + secs
    while time.time() < end:
        if not _alive(pid):
            return True
        time.sleep(0.05)
    return not _alive(pid)


def _reap(pid):
    if pid and _alive(pid):
        os.kill(pid, signal.SIGKILL)


def test_timeout_kills_grandchild(tmp_path):
    """Old: the grandchild `sleep 60` was alive 3 s after the timeout."""
    pidfile = tmp_path / "pid"
    pid = None
    try:
        code, _ = ft.default_run(["sh", "-c", SPAWN.format(pid=pidfile, tail="sleep 60")],
                                 os.environ.copy(), 2)
        pid = _wait_pid(pidfile)
        assert code is None
        assert _dead_within(pid, 3)
    finally:
        _reap(pid)


def test_timeout_keeps_partial_output():
    cmd = "echo partial; sleep 60"
    code, text = ft.default_run(["sh", "-c", cmd], os.environ.copy(), 2)
    assert code is None and "partial" in text


def test_clean_exit_with_stray_grandchild_is_killed_not_leaked(tmp_path):
    """Old: the grandchild outlived the call (it held the pipe, so the run was also slow)."""
    pidfile = tmp_path / "pid"
    pid = None
    start = time.time()
    try:
        code, _ = ft.default_run(
            ["sh", "-c", SPAWN.format(pid=pidfile, tail="echo 1 passed")], os.environ.copy(), 2)
        pid = _wait_pid(pidfile)
        assert time.time() - start < 6
        assert code is None
        assert _dead_within(pid, 3)
    finally:
        _reap(pid)


def _run_parent(tmp_path, hup, timeout):
    pidfile = tmp_path / "pid"
    cmd = SPAWN.format(pid=pidfile, tail="sleep 60")
    code = PARENT.format(script=SCRIPT_PATH, hup=hup, cmd=cmd, timeout=timeout)
    parent = subprocess.Popen([sys.executable, "-c", code], start_new_session=True)
    return parent, pidfile


@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGHUP])
def test_group_signal_to_parent_kills_runner_and_grandchild(tmp_path, sig):
    parent, pidfile = _run_parent(tmp_path, "signal.SIG_DFL", 60)
    pid = None
    try:
        pid = _wait_pid(pidfile)
        os.killpg(parent.pid, sig)
        assert parent.wait(timeout=5) == -sig
        assert _dead_within(pid, 3)
    finally:
        _reap(pid)
        if parent.poll() is None:
            parent.kill()
            parent.wait()


def test_ignored_sighup_is_not_taken_over(tmp_path):
    """A caller that ignores SIGHUP (nohup) keeps its run: no handler, no group kill."""
    parent, pidfile = _run_parent(tmp_path, "signal.SIG_IGN", 4)
    pid = None
    try:
        pid = _wait_pid(pidfile)
        os.killpg(parent.pid, signal.SIGHUP)
        time.sleep(1)
        assert parent.poll() is None and _alive(pid)  # run still going, not killed by SIGHUP
        assert parent.wait(timeout=10) == 0           # ends by its own timeout
        assert _dead_within(pid, 3)
    finally:
        _reap(pid)
        if parent.poll() is None:
            parent.kill()
            parent.wait()


def test_handlers_restored_after_run():
    before = (signal.getsignal(signal.SIGTERM), signal.getsignal(signal.SIGHUP))
    ft.default_run(["true"], os.environ.copy(), 5)
    assert (signal.getsignal(signal.SIGTERM), signal.getsignal(signal.SIGHUP)) == before
