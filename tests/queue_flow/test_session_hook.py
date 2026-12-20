"""The queue-session SessionStart hook (.claude/hooks/queue-session.py), run as a subprocess (the hook smoke test)."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from claudekit.queue import sessions
from tests.queue_flow.helpers.hook_runner import local_root, make_repo, run_hook, sessions_dir

SID = "sess-1"


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    return make_repo(tmp_path)


def _payload(repo: Path, sid: str = SID) -> dict:
    return {"session_id": sid, "cwd": str(repo)}


def _title(out: str) -> str:
    lines = out.splitlines()
    assert len(lines) == 1
    data = json.loads(lines[0])
    assert data["hookSpecificOutput"]["hookEventName"] == "SessionStart"
    return data["hookSpecificOutput"]["sessionTitle"]


def _adopt(tmp_path: Path, repo: Path, work_id: str, age: timedelta) -> Path:
    now = datetime.now(timezone.utc) - age
    return sessions.write_adopt(local_root(tmp_path), str(repo), work_id, now)


def test_first_run_prints_title_second_run_is_silent(tmp_path, repo):
    env = {"CK_WORK_ID": "w-test-1"}
    first = run_hook(tmp_path, _payload(repo), env=env)
    assert first.returncode == 0
    assert _title(first.stdout) == "demo:w-test-1"
    second = run_hook(tmp_path, _payload(repo), env=env)
    assert second.returncode == 0
    assert second.stdout == ""


def test_fresh_adopt_file_is_used_and_consumed(tmp_path, repo):
    path = _adopt(tmp_path, repo, "w-adopted-1", timedelta(hours=1))
    done = run_hook(tmp_path, _payload(repo))
    assert done.returncode == 0
    assert _title(done.stdout) == "demo:w-adopted-1"
    assert not path.exists()


def test_stale_adopt_file_is_ignored(tmp_path, repo):
    path = _adopt(tmp_path, repo, "w-adopted-1", timedelta(hours=24))
    done = run_hook(tmp_path, _payload(repo))
    assert done.returncode == 0
    assert re.fullmatch(r"demo:w-\d{8}-[0-9a-f]{6}", _title(done.stdout))
    assert not path.exists()


@pytest.mark.parametrize("stdin", [
    "not json", "", "[]", json.dumps({"session_id": 5}),
    json.dumps({"session_id": "../x", "cwd": "."}),
])
def test_bad_input_is_silent_and_writes_nothing(tmp_path, stdin):
    done = run_hook(tmp_path, stdin)
    assert done.returncode == 0
    assert done.stdout == ""
    assert not sessions_dir(tmp_path).exists() or not list(sessions_dir(tmp_path).iterdir())


def test_minimal_profile_does_nothing(tmp_path, repo):
    done = run_hook(tmp_path, _payload(repo), profile="minimal", env={"CK_WORK_ID": "w-test-1"})
    assert done.returncode == 0
    assert done.stdout == ""
    assert not local_root(tmp_path).exists()


def test_unreadable_home_logs_one_line(tmp_path, repo):
    bad_home = tmp_path / "homefile"
    bad_home.write_text("x", encoding="utf-8")
    done = run_hook(tmp_path, _payload(repo), env={"HOME": str(bad_home)})
    assert done.returncode == 0
    assert done.stdout == ""
    lines = (tmp_path / "hooks.log").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1 and "queue-session" in lines[0]


def test_corrupt_config_logs_one_line(tmp_path, repo):
    cfg = tmp_path / "home" / ".claude" / "queue" / "config.json"
    cfg.parent.mkdir(parents=True)
    cfg.write_text("{not json", encoding="utf-8")
    done = run_hook(tmp_path, _payload(repo))
    assert done.returncode == 0
    assert done.stdout == ""
    lines = (tmp_path / "hooks.log").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1 and "queue-session" in lines[0]
