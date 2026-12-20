"""scripts/queue-register-hooks.py --hook events on copies in tmp_path (real settings read only)."""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("qrh", REPO / "scripts" / "queue-register-hooks.py")
assert SPEC is not None and SPEC.loader is not None
qrh = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(qrh)

EV = "UserPromptSubmit"
ROW = {"id": "queue-events", "file": "queue-events.py", "runner": "python3",
       "tier": "advisory", "matcher": ""}
SESSION_ROW = {"id": "queue-session", "file": "queue-session.py", "runner": "python3",
               "tier": "advisory", "matcher": ""}


def unwired_settings() -> dict:
    """Real settings with the queue-events entry removed, so the test passes wired or not."""
    settings = json.loads((REPO / ".claude" / "settings.json").read_text(encoding="utf-8"))
    entry = qrh.build_entry(ROW)
    settings["hooks"][EV] = [r for r in settings["hooks"].get(EV, []) if r != entry]
    return settings


@pytest.fixture
def files(tmp_path):
    settings = tmp_path / "settings.json"
    settings.write_text(qrh._dump(unwired_settings()), encoding="utf-8")
    registry = tmp_path / "registry.json"
    registry.write_text(json.dumps({"events": {EV: [ROW], "SessionStart": [SESSION_ROW]}}))
    pending = tmp_path / "pending.json"
    pending.write_text(qrh._dump({EV: [qrh.build_entry(ROW)]}))
    return settings, registry, pending


def run(files, *extra, hook="events"):
    settings, registry, pending = files
    return qrh.main(["--hook", hook, "--settings", str(settings), "--registry",
                     str(registry), "--pending", str(pending), *extra])


def test_add_appends_last_and_leaves_rest_unchanged(files, capsys):
    settings, _, pending = files
    before = json.loads(settings.read_text())
    assert run(files) == 0
    after = json.loads(settings.read_text())
    assert after["hooks"][EV][-1] == qrh.build_entry(ROW)
    assert after["hooks"][EV][:-1] == before["hooks"][EV]
    after["hooks"][EV].pop()
    assert after == before
    assert json.loads(pending.read_text()) == {}
    assert capsys.readouterr().out.strip() == "wired"


def test_second_run_already_wired(files, capsys):
    run(files)
    first = files[0].read_bytes()
    capsys.readouterr()
    assert run(files) == 0
    assert capsys.readouterr().out.strip() == "already wired"
    assert files[0].read_bytes() == first


def test_check_before_and_after(files, capsys):
    assert run(files, "--check") == 1
    assert capsys.readouterr().out.strip() == "not wired"
    run(files)
    capsys.readouterr()
    assert run(files, "--check") == 0
    assert capsys.readouterr().out.strip() == "wired"


def test_remove_restores_and_readds_pending(files, capsys):
    settings, _, pending = files
    original = settings.read_bytes()
    run(files)
    assert run(files, "--remove") == 0
    assert settings.read_bytes() == original
    assert json.loads(pending.read_text()) == {EV: [qrh.build_entry(ROW)]}


def test_session_hook_still_works(files, capsys):
    settings = files[0]
    doc = json.loads(settings.read_text())
    entry = qrh.build_entry(SESSION_ROW)
    doc["hooks"]["SessionStart"] = [r for r in doc["hooks"]["SessionStart"] if r != entry]
    settings.write_text(qrh._dump(doc), encoding="utf-8")
    assert run(files, hook="session") == 0
    after = json.loads(settings.read_text())
    assert after["hooks"]["SessionStart"][-1] == entry
    assert json.loads(settings.read_text())["hooks"][EV] == doc["hooks"][EV]


def test_real_registry_row_is_last_and_wrapper_shaped():
    registry = json.loads((REPO / ".claude/hooks/dispatch-registry.json").read_text())
    rows = registry["events"][EV]
    assert rows[-1]["id"] == "queue-events"
    entry = qrh.build_entry(rows[-1])
    command = entry["hooks"][0]["command"]
    assert command.startswith("bash -c 'ROOT=") and "/.claude/hooks/queue-events.py" in command


def test_registered_hook_runs_and_is_off_in_minimal():
    hook = REPO / ".claude" / "hooks" / "queue-events.py"
    env = dict(os.environ, ECC_HOOK_PROFILE="minimal")
    r = subprocess.run([sys.executable, str(hook)], input="{}", capture_output=True,
                       text=True, env=env, timeout=30)
    assert (r.returncode, r.stdout) == (0, "")
