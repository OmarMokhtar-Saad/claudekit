"""Contract tests for the stdlib-only atomic_io helper (real processes, real kills)."""
from __future__ import annotations

import importlib.util
import json
import os
import signal
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / ".claude" / "operations" / "scripts"
sys.path.insert(0, str(ROOT / "src"))
from claudekit import adapt  # noqa: E402


def load():
    spec = importlib.util.spec_from_file_location("atomic_io_under_test", SCRIPTS / "atomic_io.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


aio = load()

PRELUDE = (
    "import sys, os, json, time, signal\n"
    f"sys.path.insert(0, {str(SCRIPTS)!r})\n"
    "import atomic_io\n"
)


def child(code, *args, timeout=60):
    return subprocess.run([sys.executable, "-I", "-c", PRELUDE + code, *args],
                          capture_output=True, text=True, timeout=timeout)


def spawn(code, *args):
    return subprocess.Popen([sys.executable, "-I", "-c", PRELUDE + code, *args],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def recorder(monkeypatch, module):
    events = []
    real_fsync, real_replace = os.fsync, os.replace

    def rec_fsync(fd):
        events.append(("fsync", "dir" if stat.S_ISDIR(os.fstat(fd).st_mode) else "file"))
        return real_fsync(fd)

    def rec_replace(a, b):
        events.append(("replace", ""))
        return real_replace(a, b)

    monkeypatch.setattr(module.os, "fsync", rec_fsync)
    monkeypatch.setattr(module.os, "replace", rec_replace)
    return events


def test_fsync_file_then_replace_then_fsync_dir(tmp_path, monkeypatch):
    events = recorder(monkeypatch, aio)
    aio.atomic_write_text(str(tmp_path / "a.json"), "{}")
    assert events == [("fsync", "file"), ("replace", ""), ("fsync", "dir")]


def test_adapt_and_atomic_io_share_the_same_syscall_order(tmp_path, monkeypatch):
    live_a = recorder(monkeypatch, aio)
    aio.atomic_write_text(str(tmp_path / "a.txt"), "x")
    ev_a = list(live_a)  # both modules share one os; later calls also feed live_a
    ev_b = recorder(monkeypatch, adapt)
    adapt.write_atomic(tmp_path / "b.txt", "x")
    assert ev_a == ev_b


KILL_AT = (
    "target, seam = sys.argv[1], sys.argv[2]\n"
    "setattr(atomic_io.os, seam, lambda *a, **k: os.kill(os.getpid(), signal.SIGKILL))\n"
    "atomic_io.atomic_write_text(target, '{\"new\": 2}')\n"
)


@pytest.mark.parametrize("seam", ["replace", "fsync"])
def test_kill_mid_write_leaves_old_file_intact(tmp_path, seam):
    target = tmp_path / "settings.json"
    target.write_text('{"old": 1}', encoding="utf-8")
    r = child(KILL_AT, str(target), seam)
    assert r.returncode == -signal.SIGKILL
    assert json.loads(target.read_text(encoding="utf-8")) == {"old": 1}
    aio.atomic_write_text(str(target), '{"new": 2}')  # a leftover .tmp blocks nothing
    assert json.loads(target.read_text(encoding="utf-8")) == {"new": 2}


def test_failed_replace_cleans_tmp(tmp_path, monkeypatch):
    target = tmp_path / "a.json"
    target.write_text("old", encoding="utf-8")

    def boom(*_a):
        raise OSError("refused")

    monkeypatch.setattr(aio.os, "replace", boom)
    with pytest.raises(OSError):
        aio.atomic_write_text(str(target), "new")
    assert target.read_text(encoding="utf-8") == "old"
    assert [p for p in tmp_path.iterdir() if p.name.endswith(".tmp")] == []


def test_mode_carried_and_symlink_target_updated_in_place(tmp_path):
    real = tmp_path / "real.json"
    real.write_text("old", encoding="utf-8")
    real.chmod(0o644)
    link = tmp_path / "settings.json"
    link.symlink_to(real)
    aio.atomic_write_text(str(link), "new")
    assert link.is_symlink()
    assert real.read_text(encoding="utf-8") == "new"
    assert stat.S_IMODE(real.stat().st_mode) == 0o644


def test_lock_timeout(tmp_path):
    target = str(tmp_path / "t.json")
    code = ("try:\n"
            "    with atomic_io.file_lock(sys.argv[1], timeout=0.3): pass\n"
            "except TimeoutError:\n"
            "    sys.exit(7)\n")
    with aio.file_lock(target):
        assert child(code, target).returncode == 7
    assert child(code, target).returncode == 0


UPDATE = (
    "path, key, mode = sys.argv[1:4]\n"
    "def fn(text):\n"
    "    d = json.loads(text)\n"
    "    time.sleep(0.2)\n"
    "    d[key] = 1\n"
    "    return json.dumps(d)\n"
    "while not os.path.exists(path + '.go'): time.sleep(0.01)\n"
    "if mode == 'lock':\n"
    "    atomic_io.locked_update(path, fn, timeout=60)\n"
    "else:\n"
    "    atomic_io.atomic_write_text(path, fn(open(path).read()))\n"
)


def run_race(tmp_path, mode, tag):
    path = tmp_path / f"{tag}.json"
    path.write_text("{}", encoding="utf-8")
    procs = [spawn(UPDATE, str(path), f"k{i}", mode) for i in range(8)]
    time.sleep(0.5)
    Path(str(path) + ".go").write_text("go")
    for p in procs:
        p.communicate(timeout=60)
        assert p.returncode == 0
    return json.loads(path.read_text(encoding="utf-8"))


def test_concurrent_locked_update_loses_no_keys(tmp_path):
    assert len(run_race(tmp_path, "lock", "locked")) == 8


def test_race_without_lock_loses_keys_control(tmp_path):
    sizes = [len(run_race(tmp_path, "nolock", f"c{n}")) for n in range(3)]
    assert min(sizes) < 8


def test_lock_file_open_is_nofollow_and_never_truncated(tmp_path):
    target = str(tmp_path / "x.json")
    lock = aio._lock_path(target)
    victim = tmp_path / "victim"
    victim.write_text("keep", encoding="utf-8")
    assert not os.path.lexists(lock), "stale lock path"
    os.symlink(victim, lock)
    try:
        with pytest.raises((OSError, TimeoutError)):
            with aio.file_lock(target, timeout=0.2):
                pass
        assert victim.read_text(encoding="utf-8") == "keep"
    finally:
        os.unlink(lock)
    with open(lock, "w", encoding="utf-8") as fh:
        fh.write("content")
    try:
        with aio.file_lock(target):
            pass
        assert Path(lock).read_text(encoding="utf-8") == "content"
    finally:
        os.unlink(lock)
    assert tempfile.gettempdir() in lock
