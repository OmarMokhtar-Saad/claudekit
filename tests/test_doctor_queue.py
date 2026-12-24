"""`ck doctor` and the opt-in queue-events hook: the pure check and its wiring."""
import json
import os
import subprocess
from pathlib import Path

import pytest
from test_doctor_json import BASH, ck, install

from claudekit.cli.doctor_queue import queue_events_check

TRUNK = {"claudekit": "main"}
FIX = "python3 scripts/queue-register-hooks.py --hook events"
FILES = [Path(".claude/settings.json"), Path(".claude/settings.local.json"),
         Path("user/settings.json")]


def _write(path, event="UserPromptSubmit", text=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    hook = {"type": "command", "command": "python3 .claude/hooks/queue-events.py"}
    path.write_text(text if text is not None
                    else json.dumps({"hooks": {event: [{"hooks": [hook]}]}}))


def _run(project, repo="claudekit", has_script=True):
    return queue_events_check(project, FILES, repo, TRUNK, has_script)


@pytest.mark.parametrize("repo", ["other", None])
def test_not_a_queue_repo_is_skipped(tmp_path, repo):
    assert _run(tmp_path, repo) == ("skip", "not a queue repo", None)


@pytest.mark.parametrize("where", FILES)
def test_wired_in_any_settings_file_passes(tmp_path, where):
    _write(tmp_path / where)
    assert _run(tmp_path) == (True, "wired", None)


@pytest.mark.parametrize("text", [
    None, "{not json", "[]", '{"hooks": []}', '{"hooks": {"UserPromptSubmit": [1]}}',
    '{"hooks": {"UserPromptSubmit": [{"hooks": [{"command": 3}]}]}}',
])
def test_unwired_or_unreadable_warns_with_the_fix(tmp_path, text):
    if text is not None:
        _write(tmp_path / FILES[0], text=text)
    cond, detail, fix = _run(tmp_path)
    assert (cond, fix) == ("warn", FIX)
    assert "are not recorded" in detail


def test_another_event_does_not_count(tmp_path):
    _write(tmp_path / FILES[0], event="SessionStart")
    assert _run(tmp_path)[0] == "warn"


def test_without_the_script_there_is_no_fix_command(tmp_path):
    cond, detail, fix = _run(tmp_path, has_script=False)
    assert (cond, fix) == ("warn", None)
    assert detail.endswith("(scripts/queue-register-hooks.py)")


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    if BASH is None:
        pytest.skip("needs bash")
    proj = install(tmp_path_factory.mktemp("queue-doctor"), "--full")
    cfg = proj / ".claude" / "hooks" / "config.json"
    data = json.loads(cfg.read_text(encoding="utf-8"))
    # Unset commands are a fresh install's own warnings; --strict would fail on them.
    data.setdefault("project", {}).update(build_cmd="true", test_cmd="true", lint_cmd="true")
    cfg.write_text(json.dumps(data), encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(proj)], check=True)
    subprocess.run(["git", "-C", str(proj), "config", "remote.origin.url",
                    "https://example.invalid/x/claudekit.git"], check=True)
    return proj


def _strict(project, tmp_path, monkeypatch, config):
    monkeypatch.setenv("CLAUDEKIT_QUEUE_CONFIG", str(config))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude-home"))
    # CI's test job has no shellcheck, and doctor only asks whether it is on PATH.
    shim = tmp_path / "bin" / "shellcheck"
    shim.parent.mkdir()
    shim.write_text("#!/bin/sh\nexit 0\n")
    shim.chmod(0o755)
    monkeypatch.setenv("PATH", str(shim.parent) + os.pathsep + os.environ["PATH"])
    done = ck("doctor", "--strict", "--json", cwd=project)
    rows = json.loads(done.stdout)["checks"]
    return done, next(r for r in rows if r["name"] == "queue-events hook"), rows


def test_strict_exits_zero_without_a_queue_config(project, tmp_path, monkeypatch):
    done, row, rows = _strict(project, tmp_path, monkeypatch, tmp_path / "missing.json")
    assert row["status"] == "skip"
    assert done.returncode == 0, [r for r in rows if r["status"] in ("warn", "fail")]


def test_strict_fails_in_a_queue_repo_without_the_hook(project, tmp_path, monkeypatch):
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"trunk": TRUNK}))
    done, row, _rows = _strict(project, tmp_path, monkeypatch, config)
    assert (done.returncode, row["status"]) == (1, "warn")
