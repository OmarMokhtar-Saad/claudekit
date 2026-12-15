"""batch-reads-nudge A-F20: commands over MAX_COMMAND are never fed to shlex.split."""

import importlib.util
import json

from audit_state_helpers import HOOKS, hook_env, mutant_copy, run_py

HOOK = HOOKS / "batch-reads-nudge.py"


def _load(hook=HOOK):
    spec = importlib.util.spec_from_file_location("brn", str(hook))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _boom(*_args, **_kwargs):
    raise AssertionError("shlex.split called")


def _oversize_scenario(hook, monkeypatch):
    module = _load(hook)
    monkeypatch.setattr(module.shlex, "split", _boom)
    try:
        return module.is_read_only("echo " + "y" * 200000) is False
    except AssertionError:
        return False


def test_oversize_command_is_not_split(monkeypatch):
    assert _oversize_scenario(HOOK, monkeypatch)


def test_boundary_is_exactly_max_command():
    module = _load()
    limit = module.MAX_COMMAND
    assert module.is_read_only("cat " + "a" * (limit - 4)) is True
    assert module.is_read_only("cat " + "a" * (limit - 3)) is False


def test_oversize_end_to_end_resets_the_streak(tmp_path):
    payload = json.dumps({"session_id": "big", "tool_name": "Bash",
                          "tool_input": {"command": "echo " + "y" * 200000}})
    res = run_py(HOOK, payload, hook_env(tmp_path))
    assert res.returncode == 0 and res.stderr == "" and res.stdout == ""
    state = tmp_path / ".claude" / "hooks" / ".state" / "read-streak-big"
    assert state.read_text().strip() == "0"


def test_guard_mutant_is_caught(tmp_path, monkeypatch):
    mutant = mutant_copy(HOOK, tmp_path, "if len(command) > MAX_COMMAND:", "if False:")
    assert not _oversize_scenario(mutant, monkeypatch)
