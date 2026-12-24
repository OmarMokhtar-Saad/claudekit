"""ck queue approve|drop|pause|resume refuse; mine and adopt are local and read-only on the queue."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from claudekit.queue import sessions
from tests.queue_flow.helpers.events_rig import checks_event, rig
from tests.queue_flow.helpers.fakes import make_entry

ROOT = Path(__file__).resolve().parents[2]


def ck(tmp_path, *argv, env=None, cwd=None):
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    full = {k: v for k, v in os.environ.items()
            if k not in ("CK_WORK_ID", "CLAUDE_CODE_SESSION_ID")}
    # Apple's Python writes bytecode under $HOME/Library/Caches; the snapshot tests need a quiet home.
    full.update(HOME=str(home), PYTHONPATH=str(ROOT / "src"), PYTHONDONTWRITEBYTECODE="1")
    full.update(env or {})
    return subprocess.run([sys.executable, "-m", "claudekit.cli.main", "queue", *argv],
                          capture_output=True, text=True, timeout=30, env=full,
                          cwd=str(cwd or tmp_path), check=False)


def snapshot(tmp_path):
    return sorted((str(p.relative_to(tmp_path)), p.stat().st_mtime_ns)
                  for p in tmp_path.rglob("*"))


@pytest.mark.parametrize("argv", [("approve", "12"), ("drop", "12"), ("pause",), ("resume",)])
def test_agent_verbs_refuse_and_write_nothing(tmp_path, argv):
    rig(tmp_path, entries=[])
    before = snapshot(tmp_path)
    done = ck(tmp_path, *argv)
    assert done.returncode == 2
    assert "type: /queue " + " ".join(argv) in done.stderr
    assert snapshot(tmp_path) == before


def _queue(tmp_path):
    mine = make_entry(pr=3, work_id="w-a", title="Fix \x1b[31mthe\nbug")
    other = make_entry(pr=4, work_id="w-b")
    done = make_entry(pr=5, work_id="w-a", state="merged")
    return rig(tmp_path, entries=[mine, other, done]), tmp_path / "home" / ".claude" / "queue" / "state"


def test_mine_lists_only_open_entries_of_the_work_id(tmp_path):
    _r, state = _queue(tmp_path)
    out = ck(tmp_path, "mine", "--root", str(state), env={"CK_WORK_ID": "w-a"})
    assert out.returncode == 0
    assert out.stdout.splitlines() == ["#3 queued Fix [31mthe" + "bug"]


def test_mine_json_rows_for_open_entries(tmp_path):
    with_events = make_entry(pr=3, work_id="w-a", events=[checks_event(1, "a"), checks_event(7, "b")])
    bare = make_entry(pr=6, work_id="w-a")
    rig(tmp_path, entries=[with_events, bare, make_entry(pr=5, work_id="w-a", state="merged"),
                           make_entry(pr=4, work_id="w-b")])
    state = tmp_path / "home" / ".claude" / "queue" / "state"
    out = ck(tmp_path, "mine", "--json", "--root", str(state), env={"CK_WORK_ID": "w-a"})
    rows = json.loads(out.stdout)
    assert out.returncode == 0 and len(out.stdout.splitlines()) == 1
    assert [r["pr"] for r in rows] == [3, 6]
    keys = {"work_id", "repo", "pr", "head_sha", "state", "last_event_id"}
    assert all(set(r) == keys for r in rows)
    assert [r["last_event_id"] for r in rows] == [7, None]


def test_mine_json_nothing_open_is_an_empty_list(tmp_path):
    _r, state = _queue(tmp_path)
    out = ck(tmp_path, "mine", "--json", "--root", str(state), env={"CK_WORK_ID": "w-none"})
    assert out.returncode == 0 and out.stdout == "[]\n"


def test_mine_json_without_a_work_id_exits_one_with_empty_stdout(tmp_path):
    _r, state = _queue(tmp_path)
    done = ck(tmp_path, "mine", "--json", "--root", str(state))
    assert done.returncode == 1 and done.stdout == ""


def test_mine_without_a_work_id_exits_one(tmp_path):
    _r, state = _queue(tmp_path)
    done = ck(tmp_path, "mine", "--root", str(state))
    assert done.returncode == 1 and "no work id" in done.stderr


def test_mine_uses_the_session_record(tmp_path):
    _r, state = _queue(tmp_path)
    out = ck(tmp_path, "mine", "--root", str(state), env={"CLAUDE_CODE_SESSION_ID": "sess-1"})
    assert out.returncode == 0 and out.stdout.startswith("#3 ")


def test_adopt_writes_the_adopt_file(tmp_path):
    _r, state = _queue(tmp_path)
    work = tmp_path / "work"
    work.mkdir()
    done = ck(tmp_path, "adopt", "3", "--root", str(state), cwd=work)
    assert done.returncode == 0 and "w-a" in done.stdout
    key = sessions.adopt_key(str(work))
    path = tmp_path / "home" / ".claude" / "queue-local" / "adopt" / (key + ".json")
    assert '"w-a"' in path.read_text()


def test_adopt_unknown_pr_exits_one_and_writes_nothing(tmp_path):
    _r, state = _queue(tmp_path)
    before = snapshot(tmp_path)
    done = ck(tmp_path, "adopt", "99", "--root", str(state))
    assert done.returncode == 1 and snapshot(tmp_path) == before



def test_queue_command_file_is_the_documented_shape():
    text = (ROOT / ".claude" / "commands" / "queue.md").read_text()
    front = text.split("---")[1]
    assert "description:" in front and "argument-hint:" in front
    for name in ("ck queue mine", "ck queue adopt", "ck queue status"):
        assert name in text
    risky = [ln for ln in text.splitlines()
             if "ck queue approve" in ln and "Do NOT" not in ln]
    assert risky == []
    assert ("Do NOT run `ck queue approve|drop|pause|resume` and do not write any file under the "
            "queue inbox") in text
    assert "NOT recorded: the queue-events hook is not wired in this project." in text
