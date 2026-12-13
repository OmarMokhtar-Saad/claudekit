"""install.sh holds a per-project lock, and removes staging + lock on every exit path.

Live-lock, exit-path and release tests. Dead-holder, EPERM and race tests live in
test_install_lock_stale.py (which reuses the helpers below).
"""
import os
import signal
import subprocess
import time

import pytest
from test_install_signals import (
    BASH,
    INSTALL,
    _env,
    _first_install,
    _shim,
    _signalled_install,
)

pytestmark = pytest.mark.skipif(BASH is None, reason="bash required")


def run_install(tmp_path, target, *flags):
    env, _ = _env(tmp_path)
    return subprocess.run(
        [BASH, str(INSTALL), str(target), *flags],
        env=env, capture_output=True, text=True, timeout=120,
    )


def make_blocking_env(tmp_path):
    """Env whose `git --git-dir` call blocks (mid-staging); returns (env, marker)."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    marker = tmp_path / "marker"
    _shim(bin_dir, "git", "--git-dir", marker)
    env, _ = _env(tmp_path, bin_dir)
    return env, marker


def start_blocked(env, target, out_path):
    with open(out_path, "w") as out:
        return subprocess.Popen(
            [BASH, str(INSTALL), str(target), "--minimal", "--yes"],
            env=env, stdout=out, stderr=subprocess.STDOUT, start_new_session=True,
        )


def wait_for(path, proc, what, timeout=60):
    deadline = time.time() + timeout
    while not path.exists():
        assert proc.poll() is None, "exited before %s" % what
        assert time.time() < deadline, "never reached " + what
        time.sleep(0.05)


def kill_group(proc):
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    proc.wait()


def test_second_concurrent_install_is_refused(tmp_path):
    target = tmp_path / "proj"
    target.mkdir()
    _first_install(tmp_path, target)
    env, marker = make_blocking_env(tmp_path)
    a = start_blocked(env, target, tmp_path / "a.txt")
    try:
        wait_for(marker, a, "the mid-staging shim")
        b = run_install(tmp_path, target, "--minimal", "--force")
        assert b.returncode == 1, b.stdout + b.stderr
        assert "Another claudekit install" in b.stdout + b.stderr
        assert (target / (".claude.staging.%d" % a.pid)).is_dir()
        assert (target / ".claude.install.lock" / "pid").read_text().strip() == str(a.pid)
    finally:
        kill_group(a)
    # SIGKILL leaves the lock and staging behind; the next run takes over and sweeps.
    c = run_install(tmp_path, target, "--minimal", "--force")
    assert c.returncode == 0, c.stdout + c.stderr
    assert not (target / ".claude.install.lock").exists()
    assert not list(target.glob(".claude.staging.*"))


def test_exit_path_leaves_no_staging_or_lock(tmp_path):
    target = tmp_path / "proj"
    target.mkdir()
    r = run_install(tmp_path, target, "--full", "--force")
    assert r.returncode == 0, r.stdout + r.stderr
    (target / ".claude" / "sentinel.txt").write_text("keep me")
    (target / ".claude" / "settings.json").write_text("[]")
    r = run_install(tmp_path, target, "--full", "--force")
    assert r.returncode == 1, r.stdout + r.stderr
    assert not list(target.glob(".claude.staging.*"))
    assert not (target / ".claude.install.lock").exists()
    assert (target / ".claude" / "sentinel.txt").read_text() == "keep me"


def test_lock_released_on_success_and_on_sigterm(tmp_path):
    target = tmp_path / "proj"
    target.mkdir()
    ok = run_install(tmp_path, target, "--minimal", "--force")
    assert ok.returncode == 0, ok.stdout + ok.stderr
    assert not (target / ".claude.install.lock").exists()
    rc, out, _listing, _tmpdir = _signalled_install(
        tmp_path, target, "git", "--git-dir", signal.SIGTERM)
    assert rc == 143, (rc, out)
    assert not (target / ".claude.install.lock").exists()
    assert not list(target.glob(".claude.staging.*"))
