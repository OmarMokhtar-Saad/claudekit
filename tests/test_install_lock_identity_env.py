"""Lock identity under a different environment, a hostile comm name and a missing ps."""
import shutil
import subprocess
from pathlib import Path

import pytest
from test_install_lock import (
    BASH,
    INSTALL,
    _env,
    _first_install,
    kill_group,
    make_blocking_env,
    start_blocked,
    wait_for,
)
from test_install_lock_stale import make_lock

pytestmark = [pytest.mark.serial, pytest.mark.skipif(BASH is None, reason="bash required")]


def _second(env, target):
    return subprocess.run(
        [BASH, str(INSTALL), str(target), "--minimal", "--force"],
        env=env, capture_output=True, text=True, timeout=120,
    )


def _held(tmp_path, **extra):
    target = tmp_path / "proj"
    target.mkdir()
    _first_install(tmp_path, target)
    env, marker = make_blocking_env(tmp_path)
    env.update(extra)
    a = start_blocked(env, target, tmp_path / "a.txt")
    wait_for(marker, a, "the mid-staging shim")
    return target, a


def test_start_record_does_not_depend_on_tz_or_locale(tmp_path):
    target, a = _held(tmp_path, TZ="Asia/Tokyo", LC_ALL="C")
    try:
        env, _ = _env(tmp_path)
        env.update(TZ="America/Los_Angeles", LC_ALL="en_US.UTF-8")
        r = _second(env, target)
        assert r.returncode == 1, r.stdout + r.stderr
        assert "Another claudekit install" in r.stdout + r.stderr
    finally:
        kill_group(a)


@pytest.mark.skipif(not Path("/proc/self/stat").exists(), reason="needs /proc")
def test_proc_start_parses_comm_with_spaces_and_parens(tmp_path):
    """A naive `$22` split mismatches and would take the lock over."""
    exe = tmp_path / "a) 1 2 b"
    shutil.copy(shutil.which("sleep"), exe)
    p = subprocess.Popen([str(exe), "300"])
    try:
        stat = Path("/proc/%d/stat" % p.pid).read_text()
        field22 = stat.rpartition(") ")[2].split()[19]
        target = tmp_path / "proj"
        target.mkdir()
        lock = make_lock(target, p.pid)
        (lock / "start").write_text("proc:%s\n" % field22)
        env, _ = _env(tmp_path)
        r = _second(env, target)
        assert r.returncode == 1, r.stdout + r.stderr
    finally:
        p.kill()
        p.wait()


def test_unavailable_identity_source_is_refused_not_taken_over(tmp_path):
    target, a = _held(tmp_path)
    try:
        shim = tmp_path / "psbin"
        shim.mkdir()
        (shim / "ps").write_text("#!/bin/bash\nexit 1\n")
        (shim / "ps").chmod(0o755)
        env, _ = _env(tmp_path, shim)
        r = _second(env, target)
        assert r.returncode == 1, r.stdout + r.stderr
    finally:
        kill_group(a)
