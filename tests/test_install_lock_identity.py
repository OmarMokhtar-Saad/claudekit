"""Lock identity: the refusal names the real blocker, and a lock whose pid now belongs to a
different process (reused pid) is taken over, while anything unproven keeps refusing."""
import subprocess
import time

import pytest
from test_install_lock import (
    BASH,
    _first_install,
    kill_group,
    make_blocking_env,
    run_install,
    start_blocked,
    wait_for,
)
from test_install_lock_stale import dead_pid, make_lock

pytestmark = [pytest.mark.serial, pytest.mark.skipif(BASH is None, reason="bash required")]


@pytest.fixture
def sleeper():
    procs = []

    def spawn():
        p = subprocess.Popen(["sleep", "300"])
        procs.append(p)
        return p

    yield spawn
    for p in procs:
        p.kill()
        p.wait()


def _lock(target):
    return target / ".claude.install.lock"


def _reused_pid_lock(tmp_path, spawn):
    """A killed real install's lock whose pid now points at a live, unrelated `sleep`."""
    target = tmp_path / "proj"
    target.mkdir()
    _first_install(tmp_path, target)
    env, marker = make_blocking_env(tmp_path)
    a = start_blocked(env, target, tmp_path / "a.txt")
    try:
        wait_for(marker, a, "the mid-staging shim")
    finally:
        kill_group(a)
    time.sleep(1.1)  # the start second and tick must differ from the sleeper's
    s = spawn()
    (_lock(target) / "pid").write_text("%d\n" % s.pid)
    return target, s


def test_refuse_names_live_takeover_holder_not_dead_lock_pid(tmp_path, sleeper):
    """Old behaviour: the message named the dead lock pid, not the takeover holder."""
    target = tmp_path / "proj"
    target.mkdir()
    dead, live = dead_pid(), sleeper()
    lock = make_lock(target, dead)
    take = target / ".claude.install.lock.takeover"
    take.mkdir()
    (take / "pid").write_text("%d\n" % live.pid)
    r = run_install(tmp_path, target, "--minimal", "--force")
    out = r.stdout + r.stderr
    assert r.returncode == 1, out
    assert "(pid %d)" % live.pid in out
    assert str(dead) not in out
    assert take.is_dir() and lock.is_dir()


def test_refuse_for_young_pidless_takeover_mutex_says_pid_unknown(tmp_path):
    target = tmp_path / "proj"
    target.mkdir()
    dead = dead_pid()
    make_lock(target, dead)
    (target / ".claude.install.lock.takeover").mkdir()
    r = run_install(tmp_path, target, "--minimal", "--force")
    out = r.stdout + r.stderr
    assert r.returncode == 1, out
    assert "pid unknown" in out
    assert str(dead) not in out


def test_lock_records_holder_start_while_held(tmp_path):
    target = tmp_path / "proj"
    target.mkdir()
    _first_install(tmp_path, target)
    env, marker = make_blocking_env(tmp_path)
    a = start_blocked(env, target, tmp_path / "a.txt")
    try:
        wait_for(marker, a, "the mid-staging shim")
        start = (_lock(target) / "start").read_text().strip()
        assert start.startswith(("proc:", "ps:")), start
    finally:
        kill_group(a)


def test_live_holder_with_matching_start_is_still_refused(tmp_path):
    target = tmp_path / "proj"
    target.mkdir()
    _first_install(tmp_path, target)
    env, marker = make_blocking_env(tmp_path)
    a = start_blocked(env, target, tmp_path / "a.txt")
    try:
        wait_for(marker, a, "the mid-staging shim")
        before = {p.name: p.read_text() for p in _lock(target).iterdir()}
        b = run_install(tmp_path, target, "--minimal", "--force")
        assert b.returncode == 1, b.stdout + b.stderr
        assert "Another claudekit install" in b.stdout + b.stderr
        assert {p.name: p.read_text() for p in _lock(target).iterdir()} == before
    finally:
        kill_group(a)


def test_live_pid_without_start_record_is_still_refused(tmp_path, sleeper):
    target = tmp_path / "proj"
    target.mkdir()
    s = sleeper()
    make_lock(target, s.pid)
    r = run_install(tmp_path, target, "--minimal", "--force")
    assert r.returncode == 1, r.stdout + r.stderr
    assert (_lock(target) / "pid").read_text().strip() == str(s.pid)


def test_reused_pid_lock_is_taken_over(tmp_path, sleeper):
    """Old behaviour: a live unrelated pid in the lock refused forever."""
    target, _s = _reused_pid_lock(tmp_path, sleeper)
    r = run_install(tmp_path, target, "--minimal", "--force")
    assert r.returncode == 0, r.stdout + r.stderr
    assert not _lock(target).exists()
    assert not list(target.glob(".claude.staging.*"))
    assert (target / ".claude").is_dir()


def test_start_record_of_other_kind_is_not_a_mismatch(tmp_path, sleeper):
    target = tmp_path / "proj"
    target.mkdir()
    s = sleeper()
    lock = make_lock(target, s.pid)
    (lock / "start").write_text("bogus:1\n")
    r = run_install(tmp_path, target, "--minimal", "--force")
    assert r.returncode == 1, r.stdout + r.stderr


def test_takeover_install_records_its_own_pid_and_start(tmp_path, sleeper):
    target, s = _reused_pid_lock(tmp_path, sleeper)
    stale = (_lock(target) / "start").read_text()
    (tmp_path / "second").mkdir()
    env, marker = make_blocking_env(tmp_path / "second")
    b = start_blocked(env, target, tmp_path / "b.txt")
    try:
        wait_for(marker, b, "the second mid-staging shim")
        assert (_lock(target) / "pid").read_text().strip() == str(b.pid) != str(s.pid)
        start = (_lock(target) / "start").read_text()
        assert start.strip() and start != stale
    finally:
        kill_group(b)
