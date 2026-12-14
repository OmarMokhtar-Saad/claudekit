"""Residual review findings: new-file mode cap, symlink writes, lock name, check ids, takeover."""
from __future__ import annotations

import os
import shutil
import stat
import subprocess

import pytest
from test_atomic_io import adapt, aio
from test_doctor_json_ids import doctor_report
from test_install_lock import BASH, INSTALL, _env
from test_install_lock_stale import dead_pid, make_lock

WRITERS = {"aio": lambda p, t: aio.atomic_write_text(str(p), t),
           "adapt": lambda p, t: adapt.write_atomic(p, t)}


@pytest.mark.parametrize("which", ["aio", "adapt"])
def test_new_file_is_never_world_writable_at_umask_zero(tmp_path, which):
    old = os.umask(0)
    try:
        WRITERS[which](tmp_path / "new.txt", "x")
    finally:
        os.umask(old)
    assert stat.S_IMODE((tmp_path / "new.txt").stat().st_mode) == 0o644


def test_secret_new_file_is_0600_even_at_umask_zero(tmp_path):
    old = os.umask(0)
    try:
        aio.atomic_write_text(str(tmp_path / "s.env"), "TOKEN=1", secret=True)
    finally:
        os.umask(old)
    assert stat.S_IMODE((tmp_path / "s.env").stat().st_mode) == 0o600


@pytest.mark.parametrize("which", ["aio", "adapt"])
def test_dangling_symlink_is_written_through_and_created(tmp_path, which):
    link = tmp_path / "link.txt"
    link.symlink_to(tmp_path / "later.txt")
    WRITERS[which](link, "hello")
    assert link.is_symlink()
    assert (tmp_path / "later.txt").read_text() == "hello"


@pytest.mark.parametrize("which", ["aio", "adapt"])
def test_symlink_into_missing_directory_raises_a_clear_error(tmp_path, which):
    link = tmp_path / "link.txt"
    link.symlink_to(tmp_path / "nodir" / "f.txt")
    with pytest.raises(OSError, match="directory does not exist"):
        WRITERS[which](link, "x")
    assert not (tmp_path / "nodir").exists()


def test_lock_name_is_the_one_older_code_used(tmp_path):
    import hashlib
    target = str(tmp_path / "t.json")
    digest = hashlib.sha256(os.path.realpath(target).encode("utf-8")).hexdigest()[:16]
    assert os.path.basename(aio._lock_path(target)) == "ck-lock-" + digest


def test_non_ascii_names_get_a_nonempty_distinct_id():
    a, b = doctor_report.check_id("日本語"), doctor_report.check_id("中文检查")
    assert a and b and a != b
    assert doctor_report.check_id("日本語 (v1)") == a


def test_shared_ids_get_a_hash_suffix_and_stay_stable():
    def ids(names):
        recs = [{"name": n, "condition": True} for n in names]
        rep = doctor_report.build_report(recs, {}, "/r", "1", False, None, 0, "v", [])
        return [c["id"] for c in rep["checks"]]

    got = ids(["Hook helper: foo", "Hook helper: bar", "Python 3.12"])
    assert len(set(got)) == 3 and got[2] == "python"
    assert ids(["Hook helper: bar", "Hook helper: foo"]) == [got[1], got[0]]


def _shim_env(tmp_path, body):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    shim = bin_dir / body[0]
    shim.write_text(body[1].replace("@REAL@", shutil.which(body[0])))
    shim.chmod(0o755)
    env, _ = _env(tmp_path, bin_dir)
    return env


def _dead_taker_setup(tmp_path):
    target = tmp_path / "proj"
    target.mkdir()
    make_lock(target, dead_pid())
    take = target / ".claude.install.lock.takeover"
    take.mkdir()
    (take / "pid").write_text("%s\n" % dead_pid())
    return target


def _run(env, target):
    return subprocess.run([BASH, str(INSTALL), str(target), "--minimal", "--force"],
                          env=env, capture_output=True, text=True, timeout=120)


@pytest.mark.skipif(BASH is None, reason="bash required")
def test_takeover_mutex_removed_underfoot_refuses_with_the_lock_message(tmp_path):
    target = _dead_taker_setup(tmp_path)
    env = _shim_env(tmp_path, ("mkdir", '#!/bin/bash\n"@REAL@" "$@" || exit $?\n'
                               'for a in "$@"; do case "$a" in *.takeover) rm -rf "$a";; esac; done\n'))
    r = _run(env, target)
    assert r.returncode == 1
    assert "Another claudekit install is running" in r.stdout + r.stderr


@pytest.mark.skipif(BASH is None, reason="bash required")
@pytest.mark.parametrize("real_reads", [1, 2])
def test_takeover_mutex_owned_by_someone_else_refuses(tmp_path, real_reads):
    """cat of the mutex pid is real `real_reads` times, then reports a foreign pid: the
    first foreign read is the check after our own write (1) or the one before the swap (2)."""
    target = _dead_taker_setup(tmp_path)
    count = tmp_path / "count"
    body = ('#!/bin/bash\nfor a in "$@"; do case "$a" in *.takeover/pid)\n'
            '  echo x >> "%s"; n=$(wc -l < "%s")\n'
            '  if [ "$n" -gt %d ]; then echo 1; exit 0; fi;; esac; done\n'
            'exec "@REAL@" "$@"\n') % (count, count, real_reads)
    r = _run(_shim_env(tmp_path, ("cat", body)), target)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "Another claudekit install is running" in r.stdout + r.stderr
