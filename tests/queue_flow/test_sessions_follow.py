"""mark_followed, update_fields, upsert and sweep."""
from __future__ import annotations

import json
import os

import pytest

from claudekit.queue import sessions
from claudekit.queue.sessions import SessionRecord, SessionStore
from tests.queue_flow.helpers.fakes import NOW, FixedClock


def rec(**kw) -> SessionRecord:
    base = dict(work_id="w1", repo="demo", machine="pro", started="2026-12-20T12:00:00Z")
    base.update(kw)
    return SessionRecord(**base)


def make(tmp_path) -> SessionStore:
    return SessionStore(tmp_path, FixedClock())


def age(path, seconds):
    stamp = NOW.timestamp() - seconds
    os.utime(path, (stamp, stamp))


def test_mark_followed_targets_only_other_sessions_with_that_work_id(tmp_path):
    store = make(tmp_path)
    store.save("a", rec())
    store.save("b", rec())
    store.save("c", rec(work_id="other"))
    (tmp_path / "sessions" / "bad.json").write_text("not json")
    assert store.mark_followed("w1", "b") == 1
    loaded_a, loaded_b, loaded_c = store.load("a"), store.load("b"), store.load("c")
    assert loaded_a is not None and loaded_a.followed_by == "b"
    assert loaded_b is not None and loaded_b.followed_by is None
    assert loaded_c is not None and loaded_c.followed_by is None


def test_newest_adopter_wins_and_equal_value_not_rewritten(tmp_path):
    store = make(tmp_path)
    store.save("a", rec())
    store.mark_followed("w1", "b")
    store.mark_followed("w1", "c")
    first = store.load("a")
    assert first is not None and first.followed_by == "c"
    path = tmp_path / "sessions" / "a.json"
    before = path.stat().st_mtime_ns
    assert store.mark_followed("w1", "c") == 0
    assert path.stat().st_mtime_ns == before


def test_update_fields_changes_only_named_and_false_when_missing(tmp_path):
    store = make(tmp_path)
    assert store.update_fields("a", title="x") is False
    store.save("a", rec(title="old"))
    assert store.update_fields("a", last_event_id=9) is True
    assert store.load("a") == rec(title="old", last_event_id=9)
    (tmp_path / "sessions" / "a.json").write_text("garbage")
    assert store.update_fields("a", title="x") is False
    assert (tmp_path / "sessions" / "a.json").read_text() == "garbage"


def test_upsert_carries_fields_written_after_load(tmp_path):
    store = make(tmp_path)
    store.save("a", rec())
    mine = store.load("a")
    assert mine is not None
    store.update_fields("a", followed_by="z", last_event_id=3)
    mine.title = "new"
    store.upsert("a", mine)
    assert store.load("a") == rec(title="new", followed_by="z", last_event_id=3)


def test_upsert_without_existing_file_saves(tmp_path):
    store = make(tmp_path)
    store.upsert("a", rec())
    assert store.load("a") == rec()


def test_sweep_removes_old_keeps_young(tmp_path):
    store = make(tmp_path)
    store.save("old", rec())
    store.save("young", rec())
    store.save("live15", rec())
    age(tmp_path / "sessions" / "old.json", 15 * 86400)
    age(tmp_path / "sessions" / "live15.json", 15 * 86400)
    age(tmp_path / "sessions" / "young.json", 13 * 86400)
    adopt_old = sessions.write_adopt(tmp_path, "/d1", "w1", NOW)
    adopt_new = sessions.write_adopt(tmp_path, "/d2", "w1", NOW)
    age(adopt_old, sessions.ADOPT_TTL_S)
    age(adopt_new, sessions.ADOPT_TTL_S - 60)
    taken_old = tmp_path / "adopt" / "k.json.taken.123"
    taken_new = tmp_path / "adopt" / "k2.json.taken.123"
    tmp_old = tmp_path / "sessions" / ".x.1.tmp"
    for path in (taken_old, taken_new, tmp_old):
        path.write_text("{}")
    age(taken_old, 3601)
    age(tmp_old, 3601)
    age(taken_new, 60)
    store.sweep()
    assert store.load("young") is not None
    assert store.load("old") is None and store.load("live15") is None
    assert not adopt_old.exists() and adopt_new.exists()
    assert not taken_old.exists() and not tmp_old.exists() and taken_new.exists()


def test_sweep_on_missing_root_is_quiet(tmp_path):
    SessionStore(tmp_path / "nothing", FixedClock()).sweep()


def test_upsert_keeps_followed_seen_from_disk(tmp_path):
    store = make(tmp_path)
    store.save("a", rec())
    store.update_fields("a", followed_seen="z")
    store.upsert("a", rec(title="new"))
    loaded = store.load("a")
    assert loaded is not None and loaded.followed_seen == "z" and loaded.title == "new"


@pytest.mark.parametrize("bad", [7, "x y", ["z"]])
def test_bad_followed_seen_parses_to_none(tmp_path, bad):
    store = make(tmp_path)
    store.save("a", rec())
    path = tmp_path / "sessions" / "a.json"
    raw = json.loads(path.read_text())
    raw["followed_seen"] = bad
    path.write_text(json.dumps(raw))
    loaded = store.load("a")
    assert loaded is not None and loaded.followed_seen is None
