"""Session files and the adopt file: round trip, id checks, claim boundaries."""
from __future__ import annotations

import json
import os
import stat
from datetime import timedelta

import pytest

from claudekit.queue import checks, sessions
from claudekit.queue.sessions import SessionRecord, SessionStore
from tests.queue_flow.helpers.fakes import NOW, FixedClock


def rec(**kw) -> SessionRecord:
    base = dict(work_id="w1", repo="demo", machine="pro", started="2026-12-20T12:00:00Z")
    base.update(kw)
    return SessionRecord(**base)


def test_round_trip_and_modes(tmp_path):
    store = SessionStore(tmp_path, FixedClock())
    store.save("s1", rec(title="demo:w1", title_emitted=True, followed_by="s2", last_event_id=4))
    assert store.load("s1") == rec(title="demo:w1", title_emitted=True, followed_by="s2",
                                   last_event_id=4)
    assert stat.S_IMODE((tmp_path / "sessions" / "s1.json").stat().st_mode) == 0o600
    assert stat.S_IMODE((tmp_path / "sessions").stat().st_mode) == 0o700


def test_older_file_without_title_emitted_loads_false(tmp_path):
    path = tmp_path / "sessions" / "s1.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"work_id": "w1", "repo": "demo", "machine": "pro",
                                "started": "x", "last_event_id": 0, "title": "t",
                                "followed_by": None}))
    loaded = SessionStore(tmp_path, FixedClock()).load("s1")
    assert loaded is not None and loaded.title_emitted is False


@pytest.mark.parametrize("bad", ["../x", "", "a/b", "x" * 65])
def test_invalid_ids_raise(tmp_path, bad):
    store = SessionStore(tmp_path, FixedClock())
    with pytest.raises(ValueError):
        store.load(bad)
    with pytest.raises(ValueError):
        store.save(bad, rec())


@pytest.mark.parametrize("text", ["not json", "[]", '{"work_id": 5}',
                                  '{"work_id":"w","repo":"r","machine":"m","started":"s",'
                                  '"last_event_id":"x"}'])
def test_corrupt_file_loads_none(tmp_path, text):
    path = tmp_path / "sessions" / "s1.json"
    path.parent.mkdir(parents=True)
    path.write_text(text)
    assert SessionStore(tmp_path, FixedClock()).load("s1") is None


def _adopt(tmp_path, written_at, work_id="w9", raw=None):
    path = tmp_path / "adopt" / (sessions.adopt_key("/some/dir") + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(raw if raw is not None else json.dumps(
        {"work_id": work_id, "written_at": checks.iso_utc(written_at)}))
    return path


def _claim(tmp_path):
    return SessionStore(tmp_path, FixedClock()).claim_adopt("/some/dir")


def test_claim_adopt_fresh_and_second_claim_none(tmp_path):
    path = _adopt(tmp_path, NOW - timedelta(hours=23, minutes=59))
    assert _claim(tmp_path) == "w9"
    assert not path.exists()
    assert _claim(tmp_path) is None


@pytest.mark.parametrize("delta", [timedelta(hours=24), timedelta(hours=25),
                                   timedelta(minutes=-5)])
def test_claim_adopt_stale_or_future_ignored_and_deleted(tmp_path, delta):
    path = _adopt(tmp_path, NOW - delta)
    assert _claim(tmp_path) is None
    assert not path.exists()


def test_claim_adopt_malformed_and_invalid_ignored(tmp_path):
    for raw in ("not json", "[]", json.dumps({"work_id": "a b", "written_at": "2026-12-20T12:00:00Z"})):
        path = _adopt(tmp_path, NOW, raw=raw)
        assert _claim(tmp_path) is None
        assert not path.exists()


def test_write_adopt_round_trip(tmp_path):
    path = sessions.write_adopt(tmp_path, "/some/dir", "w5", NOW)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert _claim(tmp_path) == "w5"


def test_adopt_key_follows_symlinks(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    os.symlink(real, link)
    assert sessions.adopt_key(str(link)) == sessions.adopt_key(str(real))
    assert len(sessions.adopt_key(str(real))) == 12

