"""fleet-sync settings edits: CRLF preservation and truthful error reporting."""
from __future__ import annotations

from pathlib import Path

import pytest
from test_fleet_sync_atomic import BEFORE, WINDOW, fs, project


def test_crlf_settings_keep_crlf_on_insert(tmp_path):
    proj, settings = project(tmp_path, "{}")
    settings.write_bytes(BEFORE.replace("\n", "\r\n").encode())
    status, _ = fs.carry_autocompact_window(proj, WINDOW, False)
    data = settings.read_bytes()
    assert status == "edited"
    assert b"\n" not in data.replace(b"\r\n", b"")
    assert fs.AUTOCOMPACT_KEY.encode() in data


def test_crlf_empty_object_settings_keep_crlf(tmp_path):
    proj, settings = project(tmp_path, "{}")
    settings.write_bytes(b"{}\r\n")
    status, _ = fs.carry_autocompact_window(proj, WINDOW, False)
    data = settings.read_bytes()
    assert status == "edited"
    assert data.count(b"\n") == data.count(b"\r\n") > 0


def test_dry_run_sees_crlf_text(tmp_path):
    proj, settings = project(tmp_path, "{}")
    raw = BEFORE.replace("\n", "\r\n").encode()
    settings.write_bytes(raw)
    status, _ = fs.carry_autocompact_window(proj, WINDOW, True)
    assert status == "edited"
    assert settings.read_bytes() == raw
    settings.write_bytes(b"{}\r\n")
    assert fs.carry_autocompact_window(proj, WINDOW, True)[0] == "edited"
    assert settings.read_bytes() == b"{}\r\n"


def test_unusable_lock_file_raises_oserror_not_timeout(tmp_path):
    target = tmp_path / "t.json"
    target.write_text("x")
    victim = tmp_path / "victim"
    victim.write_text("keep")
    lock = Path(fs.atomic_io._lock_path(str(target)))
    lock.symlink_to(victim)
    try:
        with pytest.raises(OSError) as ei:
            with fs.atomic_io.file_lock(str(target)):
                pass
    finally:
        lock.unlink()
    assert not isinstance(ei.value, TimeoutError)


@pytest.mark.parametrize("dry", [False, True])
def test_vanished_settings_is_skipped_not_assertion(tmp_path, monkeypatch, dry):
    proj, settings = project(tmp_path, BEFORE)
    settings.unlink()
    monkeypatch.setattr(fs.os.path, "isfile", lambda p: True)
    status, msg = fs.carry_autocompact_window(proj, WINDOW, dry)
    assert status == "skipped" and "absent" in msg


def test_permission_error_is_not_reported_as_lock_busy(tmp_path, monkeypatch):
    proj, settings = project(tmp_path, BEFORE)

    def deny(*_a):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(fs.atomic_io.os, "replace", deny)
    status, msg = fs.carry_autocompact_window(proj, WINDOW, False)
    assert status == "skipped"
    assert "lock busy" not in msg and "left alone" in msg
