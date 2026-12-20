"""session_start.run in process: title, session file, adopt, follow, error paths."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from claudekit.queue import config, session_start, sessions
from claudekit.queue.sessions import SessionStore
from claudekit.queue.store import Store
from tests.queue_flow.helpers.fakes import NOW, FixedClock, make_entry

REMOTE = "https://example.invalid/acme/demo.git"


class Env:
    def __init__(self, tmp_path: Path, role: str = "pro") -> None:
        self.root = tmp_path / "local"
        self.mirror = tmp_path / "mirror"
        self.cfg = tmp_path / "config.json"
        self.cfg.write_text(json.dumps({"role": role, "mirror_dir": str(self.mirror),
                                        "state_dir": str(self.mirror)}))
        self.clock = FixedClock()
        self.store = SessionStore(self.root, self.clock)

    def run(self, sid="s1", env=None, remote=REMOTE, cwd="/work/demo", payload=None):
        data = {"session_id": sid, "cwd": cwd} if payload is None else payload
        return session_start.run(data, env or {}, self.clock, lambda: "abcdef",
                                 lambda _cwd: remote, self.root, self.cfg)

    def enqueue(self, **kw):
        with Store(self.mirror, self.clock).transaction("demo") as queue:
            queue.entries.append(make_entry(**kw))


def title_of(result):
    return result["hookSpecificOutput"]["sessionTitle"]


@pytest.fixture
def env(tmp_path):
    return Env(tmp_path)


def test_first_run_saves_record_and_emits(env):
    out = env.run()
    assert out["hookSpecificOutput"]["hookEventName"] == "SessionStart"
    assert title_of(out) == "demo:w-20261220-abcdef"
    rec = env.store.load("s1")
    assert rec is not None
    assert (rec.machine, rec.started, rec.last_event_id) == ("pro", "2026-12-20T12:00:00Z", 0)
    assert rec.title_emitted is True and rec.followed_by is None


def test_second_run_returns_none_and_writes_nothing(env):
    env.run()
    path = env.root / "sessions" / "s1.json"
    before = path.stat()
    assert env.run() is None
    after = path.stat()
    assert (after.st_mtime_ns, after.st_ino) == (before.st_mtime_ns, before.st_ino)


def test_pr_suffix_open_only_highest_wins_and_title_change_emits(env):
    env.run(env={"CK_WORK_ID": "w1"})
    env.enqueue(pr=5, work_id="w1", state="merged")
    assert env.run(env={"CK_WORK_ID": "w1"}) is None
    env.enqueue(pr=7, work_id="w1")
    env.enqueue(pr=6, work_id="w1")
    assert title_of(env.run(env={"CK_WORK_ID": "w1"})) == "demo:w1 #7"


def test_env_beats_adopt_and_adopt_file_is_still_consumed(env):
    path = sessions.write_adopt(env.root, "/work/demo", "w-adopted", NOW)
    assert title_of(env.run(env={"CK_WORK_ID": "w-env"})) == "demo:w-env"
    assert not path.exists()


def test_resume_keeps_id(env):
    first = title_of(env.run())
    assert env.run() is None
    rec = env.store.load("s1")
    assert rec is not None and first == "demo:" + rec.work_id


def test_adopt_marks_earlier_session_followed(env):
    env.run("a", env={"CK_WORK_ID": "w9"})
    env.run("c", env={"CK_WORK_ID": "w-other"})
    sessions.write_adopt(env.root, "/work/demo", "w9", NOW)
    assert title_of(env.run("b")) == "demo:w9"
    a, b, c = env.store.load("a"), env.store.load("b"), env.store.load("c")
    assert a is not None and a.followed_by == "b"
    assert b is not None and b.followed_by is None
    assert c is not None and c.followed_by is None


def test_corrupt_own_record_is_rebuilt(env):
    env.run()
    env.store.update_fields("s1", last_event_id=4, followed_by="z")
    (env.root / "sessions" / "s1.json").write_text("garbage")
    out = env.run()
    rec = env.store.load("s1")
    assert out is not None and rec is not None
    assert (rec.started, rec.last_event_id, rec.followed_by) == ("2026-12-20T12:00:00Z", 0, None)


def test_unresolvable_repo_or_payload_writes_nothing(env):
    assert env.run(remote=None) is None
    assert env.run(payload={"session_id": "../x", "cwd": "."}) is None
    assert env.run(payload={"cwd": "."}) is None
    assert env.run(payload={"session_id": "s1"}) is None
    assert not env.root.exists()


def test_cwd_falls_back_to_project_dir(env):
    out = env.run(payload={"session_id": "s1"}, env={"CLAUDE_PROJECT_DIR": "/work/demo"})
    assert out is not None


def test_broken_config_propagates(env):
    env.cfg.write_text("{bad")
    with pytest.raises(config.ConfigError):
        env.run()


def test_broken_queue_file_gives_plain_title(env):
    env.mirror.mkdir()
    (env.mirror / "demo.json").write_text("{bad")
    assert title_of(env.run(env={"CK_WORK_ID": "w1"})) == "demo:w1"
