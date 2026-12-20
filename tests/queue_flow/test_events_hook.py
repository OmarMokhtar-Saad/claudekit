"""The queue-events UserPromptSubmit hook: grants from typed prompts, new events as data."""
from __future__ import annotations

import hashlib
import json
import os
import stat

import pytest

from claudekit.queue import events_run, sessions
from tests.queue_flow.helpers.events_rig import (
    SID,
    context,
    entry_with_events,
    rig,
    run_events_hook,
    ssh_run,
)
from tests.queue_flow.helpers.fakes import FixedClock, seq_uuid
from tests.queue_flow.helpers.ship_fakes import FakeRun, fail

HOST = "air.example.invalid"
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", HOST, "ck", "queue", "grant",
       "--json", "-"]


def call(r, prompt="hello", run=None, sid=SID):
    payload = {"session_id": sid, "cwd": "/nowhere", "prompt": prompt}
    return events_run.run(payload, {}, FixedClock(), seq_uuid(), lambda cwd: None, r.local_root,
                          r.config, run or FakeRun())


def hook(tmp_path, prompt="hello", **kw):
    return run_events_hook(tmp_path, {"session_id": SID, "cwd": "/nowhere", "prompt": prompt}, **kw)


def test_seven_events_show_five_lines_and_more(tmp_path):
    entry, nxt = entry_with_events(5, "w-a", 7)
    res = call(rig(tmp_path, entries=[entry], next_event_id=nxt))
    text = context(json.dumps(res.output))
    assert sum(line.startswith("- #5") for line in text.splitlines()) == 5
    assert "+2 more" in text


def test_commit_not_called_replays_the_same_events(tmp_path):
    entry, nxt = entry_with_events(5, "w-a", 2)
    r = rig(tmp_path, entries=[entry], next_event_id=nxt)
    first, again = call(r), call(r)
    assert first.output == again.output
    assert r.session().last_event_id == 0
    first.commit()
    assert r.session().last_event_id == 2
    assert call(r) is None


def test_update_fields_called_once_per_emitting_prompt(tmp_path, monkeypatch):
    seen = []

    class Counting(sessions.SessionStore):
        def update_fields(self, session_id, **changes):
            seen.append(changes)
            return super().update_fields(session_id, **changes)

    monkeypatch.setattr(events_run, "SessionStore", Counting)
    entry, nxt = entry_with_events(5, "w-a", 3)
    r = rig(tmp_path, entries=[entry], next_event_id=nxt)
    call(r).commit()
    assert call(r) is None
    assert [c["last_event_id"] for c in seen] == [3]


def test_followed_notice_once_then_again_for_a_new_follower(tmp_path):
    r = rig(tmp_path, entries=[], followed_by="sess-2")
    res = call(r)
    assert "now followed by another session" in context(json.dumps(res.output))
    res.commit()
    assert call(r) is None
    sessions.SessionStore(r.local_root, FixedClock()).update_fields(SID, followed_by="sess-3")
    assert call(r) is not None


def test_pro_grant_goes_over_ssh_with_exact_argv(tmp_path):
    run = ssh_run()
    res = call(rig(tmp_path, role="pro"), "/queue approve 12", run)
    assert "recorded for demo" in context(json.dumps(res.output))
    assert run.argvs() == [SSH]
    assert b'"verb":"approve"' in run.calls[0][3] and run.calls[0][2] == 8.0


def test_pro_grant_failure_says_not_recorded(tmp_path):
    res = call(rig(tmp_path, role="pro"), "/queue approve 12", FakeRun().on("ssh", answer=fail()))
    assert "NOT recorded" in context(json.dumps(res.output))


def test_typed_prompt_writes_one_grant_file(tmp_path):
    r = rig(tmp_path)
    done = hook(tmp_path, "/queue approve 12")
    assert done.returncode == 0 and "recorded" in context(done.stdout)
    (path,) = r.inbox_files()
    data = json.loads(path.read_text())
    assert data["kind"] == "grant"
    body = data["payload"]
    assert (body["verb"], body["pr"], body["repo"], body["session_id"]) == (
        "approve", 12, "demo", SID)
    assert body["prompt_sha256"] == hashlib.sha256(b"/queue approve 12").hexdigest()


@pytest.mark.parametrize("prompt", ["ck queue approve 12", "please /queue approve 12"])
def test_not_a_grant_prompt_is_silent(tmp_path, prompt):
    r = rig(tmp_path)
    done = hook(tmp_path, prompt)
    assert done.returncode == 0 and done.stdout == "" and not r.inbox_files()
    assert "ERROR" not in r.log_text()


def test_other_work_id_sees_nothing(tmp_path):
    entry, nxt = entry_with_events(5, "w-a", 2)
    r = rig(tmp_path, entries=[entry], next_event_id=nxt, work_id="w-b")
    before = r.session()
    done = hook(tmp_path)
    assert done.returncode == 0 and done.stdout == "" and r.session() == before


def test_cursor_advances_once_then_one_new_event_prints_one_line(tmp_path):
    entry, nxt = entry_with_events(5, "w-a", 7)
    r = rig(tmp_path, entries=[entry], next_event_id=nxt)
    assert "+2 more" in context(hook(tmp_path).stdout)
    assert r.session().last_event_id == 7
    assert hook(tmp_path).stdout == ""
    with r.store.transaction("demo") as queue:
        entry2, _ = entry_with_events(5, "w-a", 1, first_id=8)
        queue.entries[0].events.extend(entry2.events)
        queue.next_event_id = 9
    lines = [x for x in context(hook(tmp_path).stdout).splitlines() if x.startswith("- #")]
    assert len(lines) == 1


@pytest.mark.parametrize("kw", [{"session_id": None}, {"write_config": False},
                                {"trunk": ("other",)}, {"state_dir": False}])
def test_designed_negatives_never_crash(tmp_path, kw):
    r = rig(tmp_path, **kw)
    done = hook(tmp_path, "/queue approve 12")
    assert done.returncode == 0 and not r.inbox_files()
    assert "ERROR" not in r.log_text() and "Traceback" not in done.stderr
    if done.stdout:
        assert "NOT recorded" in context(done.stdout) or "not recorded" in context(done.stdout)


@pytest.mark.parametrize("stdin", ["not json", "[]", json.dumps({"prompt": "x"})])
def test_bad_stdin_is_silent(tmp_path, stdin):
    r = rig(tmp_path)
    done = run_events_hook(tmp_path, stdin)
    assert done.returncode == 0 and done.stdout == "" and "ERROR" not in r.log_text()


def test_corrupt_queue_file_is_skipped_silently(tmp_path):
    r = rig(tmp_path, entries=[])
    (r.store.root / "demo.json").write_text("{not json", encoding="utf-8")
    done = hook(tmp_path)
    assert done.returncode == 0 and done.stdout == "" and "ERROR" not in r.log_text()


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores file modes")
def test_failed_commit_logs_one_error_and_exits_zero(tmp_path):
    entry, nxt = entry_with_events(5, "w-a", 2)
    r = rig(tmp_path, entries=[entry], next_event_id=nxt)
    sdir = r.local_root / "sessions"
    sdir.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        done = hook(tmp_path)
    finally:
        sdir.chmod(stat.S_IRWXU)
    assert done.returncode == 0
    assert r.log_text().count("ERROR") == 1
    assert r.session().last_event_id == 0


def test_minimal_profile_does_nothing(tmp_path):
    r = rig(tmp_path)
    done = hook(tmp_path, "/queue approve 12", profile="minimal")
    assert done.returncode == 0 and done.stdout == "" and not r.inbox_files()
