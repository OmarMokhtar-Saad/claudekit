"""Review fixes: no wider-than-target temp mode while writing; CRLF kept in code-reviewer.md."""
from __future__ import annotations

import os
import stat

import pytest
from test_atomic_io import adapt, aio
from test_fleet_sync_atomic import fs


@pytest.mark.parametrize("which", ["aio", "adapt"])
def test_temp_never_wider_than_target_while_written(tmp_path, monkeypatch, which):
    target = tmp_path / "secret.env"
    target.write_text("old")
    target.chmod(0o600)
    seen = []
    real_fsync = os.fsync

    def spy(fd):
        seen.append(stat.S_IMODE(os.fstat(fd).st_mode))
        return real_fsync(fd)

    monkeypatch.setattr(os, "fsync", spy)
    old = os.umask(0o022)
    try:
        if which == "aio":
            aio.atomic_write_text(str(target), "TOKEN=abc")
        else:
            adapt.write_atomic(target, "TOKEN=abc")
    finally:
        os.umask(old)
    assert seen and seen[0] == 0o600
    assert stat.S_IMODE(target.stat().st_mode) == 0o600


def _reviewer(tmp_path, body: bytes):
    path = tmp_path / "code-reviewer.md"
    path.write_bytes(body)
    return path


def test_routing_edit_keeps_crlf(tmp_path):
    body = ("# Reviewer\n" + fs.ROUTING_ANCHOR + "\nend\n").replace("\n", "\r\n")
    path = _reviewer(tmp_path, body.encode())
    status, _ = fs.carry_routing_lines(str(path), ["python"], False)
    data = path.read_bytes()
    assert status == "edited"
    assert b"verification-gap-lens" in data and b"python-review-checklist" in data
    assert b"\n" not in data.replace(b"\r\n", b"")


def test_routing_edit_lf_unchanged_shape(tmp_path):
    body = "# Reviewer\n" + fs.ROUTING_ANCHOR + "\nend\n"
    path = _reviewer(tmp_path, body.encode())
    assert fs.carry_routing_lines(str(path), ["python"], False)[0] == "edited"
    assert b"\r" not in path.read_bytes()
    assert fs.carry_routing_lines(str(path), ["python"], False)[0] == "skipped"


def test_routing_edit_dry_run_writes_nothing(tmp_path):
    raw = ("x\r\n" + fs.ROUTING_ANCHOR + "\r\n").encode()
    path = _reviewer(tmp_path, raw)
    assert fs.carry_routing_lines(str(path), ["python"], True)[0] == "edited"
    assert path.read_bytes() == raw
