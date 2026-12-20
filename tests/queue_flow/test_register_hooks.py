"""scripts/queue-register-hooks.py on copies in tmp_path (the real settings.json is read only)."""
from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("qrh", REPO / "scripts" / "queue-register-hooks.py")
assert SPEC is not None and SPEC.loader is not None
qrh = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(qrh)

ROW = {"id": "queue-session", "file": "queue-session.py", "runner": "python3",
       "tier": "advisory", "matcher": ""}


def unwired_settings() -> dict:
    """The real settings with the queue-session entry taken out, so tests pass wired or not."""
    settings = json.loads((REPO / ".claude" / "settings.json").read_text(encoding="utf-8"))
    entry = qrh.build_entry(ROW)
    rows = settings["hooks"]["SessionStart"]
    settings["hooks"]["SessionStart"] = [r for r in rows if r != entry]
    return settings


@pytest.fixture
def files(tmp_path):
    settings = tmp_path / "settings.json"
    settings.write_text(qrh._dump(unwired_settings()), encoding="utf-8")
    registry = tmp_path / "registry.json"
    registry.write_text(json.dumps({"events": {"SessionStart": [ROW]}}))
    pending = tmp_path / "pending.json"
    pending.write_text(qrh._dump({"SessionStart": [qrh.build_entry(ROW)]}))
    return settings, registry, pending


def run(files, *extra):
    settings, registry, pending = files
    return qrh.main(["--hook", "session", "--settings", str(settings), "--registry",
                     str(registry), "--pending", str(pending), *extra])


def test_add_appends_last_and_leaves_rest_unchanged(files, capsys):
    settings, _, pending = files
    before = json.loads(settings.read_text())
    assert run(files) == 0
    after = json.loads(settings.read_text())
    assert after["hooks"]["SessionStart"][-1] == qrh.build_entry(ROW)
    assert after["hooks"]["SessionStart"][:-1] == before["hooks"]["SessionStart"]
    after["hooks"]["SessionStart"].pop()
    assert after == before
    assert json.loads(pending.read_text()) == {}
    assert qrh.is_wired(json.loads(settings.read_text()), "SessionStart", ROW)
    assert capsys.readouterr().out.strip() == "wired"


def test_second_add_is_idempotent(files, capsys):
    settings = files[0]
    run(files)
    first = settings.read_bytes()
    capsys.readouterr()
    assert run(files) == 0
    assert capsys.readouterr().out.strip() == "already wired"
    assert settings.read_bytes() == first


def test_check_before_and_after(files, capsys):
    assert run(files, "--check") == 1
    assert capsys.readouterr().out.strip() == "not wired"
    run(files)
    capsys.readouterr()
    assert run(files, "--check") == 0
    assert capsys.readouterr().out.strip() == "wired"


@pytest.mark.parametrize("text", ['{"hooks":{"SessionStart":[]}}', "not json", "[]"])
def test_bad_or_compact_settings_refused(files, text):
    settings = files[0]
    settings.write_text(text)
    assert run(files) == 2
    assert settings.read_text() == text


def test_registry_without_row_refused(files):
    settings, registry, _ = files
    registry.write_text(json.dumps({"events": {"SessionStart": []}}))
    before = settings.read_bytes()
    assert run(files) == 2
    assert settings.read_bytes() == before


def test_unknown_hook_is_argparse_exit_2():
    with pytest.raises(SystemExit) as exc:
        qrh.main(["--hook", "nope"])
    assert exc.value.code == 2


def test_real_settings_use_the_script_format():
    text = (REPO / ".claude" / "settings.json").read_text(encoding="utf-8")
    assert json.dumps(json.loads(text), indent=2, ensure_ascii=False) + "\n" == text


def test_entry_command_matches_the_wrapper_shape():
    command = qrh.build_entry(ROW)["hooks"][0]["command"]
    assert re.search(r'python3 "\$ROOT/.claude/hooks/queue-session.py"\'$', command)
