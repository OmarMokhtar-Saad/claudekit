"""install.sh lock: dead holders are taken over atomically, live holders never are."""
import os
import shutil
import subprocess
import time

import pytest
from test_install_lock import (
    BASH,
    INSTALL,
    _env,
    _first_install,
    kill_group,
    make_blocking_env,
    run_install,
    start_blocked,
)

pytestmark = pytest.mark.skipif(BASH is None, reason="bash required")


def dead_pid():
    p = subprocess.Popen(["true"])
    p.wait()
    return p.pid


def make_lock(target, pid):
    lock = target / ".claude.install.lock"
    lock.mkdir()
    (lock / "pid").write_text("%s\n" % pid)
    return lock


def test_stale_lock_from_dead_pid_is_taken_over(tmp_path):
    target = tmp_path / "proj"
    target.mkdir()
    make_lock(target, dead_pid())
    r = run_install(tmp_path, target, "--minimal", "--force")
    assert r.returncode == 0, r.stdout + r.stderr
    assert not (target / ".claude.install.lock").exists()
    assert not list(target.glob(".claude.install.lock.stale.*"))


def test_killed_install_staging_is_swept_next_run(tmp_path):
    target = tmp_path / "proj"
    target.mkdir()
    junk = target / ".claude.staging.99999"
    junk.mkdir()
    (junk / "junk").write_text("x")
    r = run_install(tmp_path, target, "--minimal", "--force")
    assert r.returncode == 0, r.stdout + r.stderr
    assert not junk.exists()


def test_live_other_uid_holder_is_not_taken_over(tmp_path):
    target = tmp_path / "proj"
    target.mkdir()
    lock = make_lock(target, 1)  # launchd/init: alive, root-owned (kill -0 EPERM)
    r = run_install(tmp_path, target, "--minimal", "--force")
    assert r.returncode == 1, r.stdout + r.stderr
    assert "Another claudekit install" in r.stdout + r.stderr
    assert (lock / "pid").read_text().strip() == "1"


def test_concurrent_takeover_of_dead_lock_has_one_winner(tmp_path):
    n = 8
    target = tmp_path / "proj"
    target.mkdir()
    _first_install(tmp_path, target)
    env, marker = make_blocking_env(tmp_path)
    for rnd in range(3):
        marker.unlink(missing_ok=True)
        make_lock(target, dead_pid())
        procs = [start_blocked(env, target, tmp_path / ("r%d-%d.txt" % (rnd, i)))
                 for i in range(n)]
        try:
            _wait_winner(marker)
            deadline = time.time() + 60
            while time.time() < deadline and sum(p.poll() is None for p in procs) > 1:
                time.sleep(0.05)
            alive = [p for p in procs if p.poll() is None]
            assert len(alive) == 1, "expected exactly one winner, got %d" % len(alive)
            losers = [p for p in procs if p is not alive[0]]
            assert all(p.returncode == 1 for p in losers), [p.returncode for p in losers]
            pid_file = target / ".claude.install.lock" / "pid"
            assert pid_file.read_text().strip() == str(alive[0].pid)
        finally:
            for p in procs:
                kill_group(p)
        # SIGKILL leaves the winner's lock/staging; a clean run sweeps them all.
        r = run_install(tmp_path, target, "--minimal", "--force")
        assert r.returncode == 0, r.stdout + r.stderr
        for pattern in (".claude.install.lock*", ".claude.staging.*"):
            assert not list(target.glob(pattern)), pattern


def _wait_winner(marker, timeout=60):
    deadline = time.time() + timeout
    while not marker.exists():
        assert time.time() < deadline, "no winner reached the shim"
        time.sleep(0.05)


def _age(path, minutes=10):
    old = time.time() - minutes * 60
    os.utime(path, (old, old))


def test_leftover_takeover_mutex_of_dead_taker_does_not_block(tmp_path):
    target = tmp_path / "proj"
    target.mkdir()
    make_lock(target, dead_pid())
    take = target / ".claude.install.lock.takeover"
    take.mkdir()
    (take / "pid").write_text("%s\n" % dead_pid())
    r = run_install(tmp_path, target, "--minimal", "--force")
    assert r.returncode == 0, r.stdout + r.stderr
    assert not list(target.glob(".claude.install.lock*"))


def test_old_empty_pid_lock_is_taken_over(tmp_path):
    target = tmp_path / "proj"
    target.mkdir()
    lock = target / ".claude.install.lock"
    lock.mkdir()
    _age(lock)
    r = run_install(tmp_path, target, "--minimal", "--force")
    assert r.returncode == 0, r.stdout + r.stderr


def test_fresh_empty_pid_lock_is_still_refused(tmp_path):
    target = tmp_path / "proj"
    target.mkdir()
    lock = target / ".claude.install.lock"
    lock.mkdir()
    r = run_install(tmp_path, target, "--minimal", "--force")
    assert r.returncode == 1, r.stdout + r.stderr
    assert "Another claudekit install" in r.stdout + r.stderr
    assert lock.is_dir() and not list(target.glob(".claude.install.lock.stale.*"))


FIND_SHIM = """#!/bin/bash
case "$*" in
  *-mmin*)
    if [[ "$1" == *.claude.install.lock ]] && [[ ! -e "{flag}" ]]; then
      : > "{flag}"
      touch "$1"
      echo "$1"
      exit 0
    fi
    ;;
esac
exec "{real}" "$@"
"""


def test_pidless_lock_that_turns_fresh_under_the_mutex_is_not_stolen(tmp_path):
    target = tmp_path / "proj"
    target.mkdir()
    lock = target / ".claude.install.lock"
    lock.mkdir()
    _age(lock)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    shim = bin_dir / "find"
    shim.write_text(FIND_SHIM.format(flag=tmp_path / "seen", real=shutil.which("find")))
    shim.chmod(0o755)
    env, _ = _env(tmp_path, bin_dir)
    r = subprocess.run([BASH, str(INSTALL), str(target), "--minimal", "--force"],
                       env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "Another claudekit install" in r.stdout + r.stderr
    assert lock.is_dir() and not list(target.glob(".claude.install.lock.stale.*"))


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0, reason="needs non-root")
def test_unwritable_target_says_so(tmp_path):
    target = tmp_path / "proj"
    target.mkdir()
    target.chmod(0o500)
    try:
        r = run_install(tmp_path, target, "--minimal", "--force")
    finally:
        target.chmod(0o700)
    out = r.stdout + r.stderr
    assert r.returncode == 1, out
    assert "not writable" in out and "Another claudekit install" not in out
