"""dod-stop-gate: the configured project.test_cmd counts as a test receipt."""
import json
import shutil

import pytest
from _dod_stop_fixtures import HOOK, HOOKS, bash, edit, result, run_hook, write_transcript

VERIFY = {"project": {"test_cmd": "./scripts/verify.sh --fast {files}"}}


def _copy(tmp_path, config):
    """Hook + helpers in tmp_path/hooks with `config` (dict, str or None) as config.json."""
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    for sibling in HOOKS.glob("dod_*.py"):
        shutil.copy(sibling, hooks)
    for name in ("dod-stop-gate.py", "reflection.py", "context-budget-gate.py"):
        shutil.copy(HOOKS / name, hooks)
    if isinstance(config, dict):
        (hooks / "config.json").write_text(json.dumps(config), encoding="utf-8")
    elif isinstance(config, str):
        (hooks / "config.json").write_text(config, encoding="utf-8")
    return hooks / HOOK.name


def _rc(tmp_path, config, command):
    hook = _copy(tmp_path, config)
    path = write_transcript(tmp_path, [edit(), bash(command, "b1"), result("b1")])
    return run_hook({"transcript_path": path}, hook_path=hook)[0]


def test_configured_test_cmd_is_a_receipt(tmp_path):
    assert _rc(tmp_path, VERIFY, "./scripts/verify.sh --fast a.py") == 0


def test_same_command_without_config_is_not_a_receipt(tmp_path):
    assert _rc(tmp_path, None, "./scripts/verify.sh --fast a.py") == 2


def test_configured_cmd_after_cd_is_a_receipt(tmp_path):
    assert _rc(tmp_path, VERIFY, "cd sub && ./scripts/verify.sh --fast a.py") == 0


def test_piped_configured_cmd_is_not_a_receipt(tmp_path):
    assert _rc(tmp_path, VERIFY, "./scripts/verify.sh | tail") == 2


def test_echo_of_configured_cmd_is_not_a_receipt(tmp_path):
    config = {"project": {"test_cmd": "just ci --all"}}
    assert _rc(tmp_path, config, "echo just ci --all") == 2


@pytest.mark.parametrize("value", ["echo", "true", "echo tests ok", ":", "just", "", 7, None])
def test_no_op_or_short_config_is_never_a_receipt(tmp_path, value):
    command = str(value) if value else "true"
    assert _rc(tmp_path, {"project": {"test_cmd": value}}, command) == 2


@pytest.mark.parametrize("config", ["{not json", "[]", '{"project": 3}', '{"project": {}}'])
def test_bad_config_fails_open_without_crashing(tmp_path, config):
    assert _rc(tmp_path, config, "./scripts/verify.sh --fast a.py") == 2


def test_symlinked_config_is_ignored(tmp_path):
    hook = _copy(tmp_path, None)
    real = tmp_path / "real.json"
    real.write_text(json.dumps(VERIFY), encoding="utf-8")
    (hook.parent / "config.json").symlink_to(real)
    lines = [edit(), bash("./scripts/verify.sh --fast a.py", "b1"), result("b1")]
    path = write_transcript(tmp_path, lines)
    assert run_hook({"transcript_path": path}, hook_path=hook)[0] == 2
