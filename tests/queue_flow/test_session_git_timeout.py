"""A slow `git config` must not silently lose the session title: one log line says why."""
from __future__ import annotations

import importlib.util
import io
import json
import subprocess
import sys
from pathlib import Path

from claudekit.queue import session_start
from tests.queue_flow.helpers.hook_runner import HOOK

HOOK_BUDGET_S = 10  # "timeout" of the queue-session entry in .claude/settings.json


def _slow(cmd, **kw):
    raise subprocess.TimeoutExpired(cmd, kw["timeout"])


def test_timeout_leaves_room_inside_the_hook_budget():
    assert 5 < session_start.GIT_REMOTE_TIMEOUT_S < HOOK_BUDGET_S


def test_timeout_returns_none_and_logs_once(tmp_path: Path):
    lines: list = []
    assert session_start.default_git_remote(tmp_path, lines.append, _slow) is None
    assert len(lines) == 1
    assert "title skipped" in lines[0] and "timed out" in lines[0]


def test_timeout_without_a_log_stays_quiet(tmp_path: Path):
    assert session_start.default_git_remote(tmp_path, run=_slow) is None


def test_other_errors_are_not_reported_as_timeouts(tmp_path: Path):
    def broken(cmd, **kw):
        raise OSError("no git")

    lines: list = []
    assert session_start.default_git_remote(tmp_path, lines.append, broken) is None
    assert lines == []


def test_hook_writes_the_timeout_line_and_exits_zero(tmp_path: Path, monkeypatch, capsys):
    spec = importlib.util.spec_from_file_location("queue_session_hook", HOOK)
    hook = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hook)
    log = tmp_path / "hooks.log"
    monkeypatch.setenv("LOG_FILE", str(log))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("ECC_HOOK_PROFILE", "standard")
    payload = {"session_id": "sess-1", "cwd": str(tmp_path)}
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
    monkeypatch.setattr(session_start.subprocess, "run", _slow)

    assert hook.main() == 0

    assert capsys.readouterr().out == ""
    written = log.read_text(encoding="utf-8").splitlines()
    assert len(written) == 1
    assert "[WARN] queue-session:" in written[0] and "title skipped" in written[0]
