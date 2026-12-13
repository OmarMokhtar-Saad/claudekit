"""atomic_io / adapt.write_atomic: umask-honoring new files, CRLF, per-uid lock name, symlinks."""
from __future__ import annotations

import os
import stat

import pytest
from test_atomic_io import adapt, aio


def _writers():
    return {"aio": lambda p, t: aio.atomic_write_text(str(p), t),
            "adapt": lambda p, t: adapt.write_atomic(p, t)}


@pytest.mark.parametrize("which", ["aio", "adapt"])
@pytest.mark.parametrize("mask,want", [(0o022, 0o644), (0o077, 0o600)])
def test_new_file_follows_umask(tmp_path, which, mask, want):
    old = os.umask(mask)
    try:
        target = tmp_path / "new.txt"
        _writers()[which](target, "x")
    finally:
        os.umask(old)
    assert stat.S_IMODE(target.stat().st_mode) == want


@pytest.mark.parametrize("which", ["aio", "adapt"])
def test_existing_mode_still_carried(tmp_path, which):
    target = tmp_path / "f.txt"
    target.write_text("a")
    target.chmod(0o640)
    _writers()[which](target, "b")
    assert stat.S_IMODE(target.stat().st_mode) == 0o640


def test_locked_update_preserves_crlf(tmp_path):
    target = tmp_path / "f.txt"
    target.write_bytes(b"a\r\nb\r\n")
    seen = []

    def fn(text):
        seen.append(text)
        return text + "c\r\n"

    assert aio.locked_update(str(target), fn) is True
    assert seen == ["a\r\nb\r\n"]
    assert target.read_bytes() == b"a\r\nb\r\nc\r\n"


def test_lock_path_differs_per_uid(tmp_path, monkeypatch):
    target = str(tmp_path / "t.json")
    monkeypatch.setattr(aio.os, "getuid", lambda: 1001, raising=False)
    a = aio._lock_path(target)
    monkeypatch.setattr(aio.os, "getuid", lambda: 1002, raising=False)
    b = aio._lock_path(target)
    assert a != b
    assert "1001" in os.path.basename(a) and "1002" in os.path.basename(b)


def test_adapt_write_atomic_keeps_symlink(tmp_path):
    real = tmp_path / "real.json"
    real.write_text("old")
    real.chmod(0o644)
    link = tmp_path / "link"
    link.symlink_to(real)
    adapt.write_atomic(link, "new")
    assert link.is_symlink()
    assert real.read_text() == "new"
    assert stat.S_IMODE(real.stat().st_mode) == 0o644
