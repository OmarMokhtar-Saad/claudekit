"""read-dedupe A-F10: the state update is serialized under atomic_io.locked_update."""

import importlib.util
import json
import time

import pytest
from audit_state_helpers import HOOKS, hold_lock, hook_env, plain_copy, run_parallel, run_py

HOOK = HOOKS / "read-dedupe.py"
TARGET = "/proj/src/file.py"


def _read(i=0):
    return json.dumps({"session_id": "s1", "tool_name": "Read",
                       "tool_input": {"file_path": TARGET, "offset": 1 + i * 1000, "limit": 5}})


def _state_file(project):
    return project / ".claude" / "hooks" / ".state" / "read-dedupe-s1.json"


def _held_lock_scenario(hook, project):
    """True when the hook waited out the lock timeout and skipped the write silently."""
    state = _state_file(project)
    state.parent.mkdir(parents=True, exist_ok=True)
    with hold_lock(state, 6.0):
        start = time.monotonic()
        res = run_py(hook, _read(), hook_env(project))
        elapsed = time.monotonic() - start
    return (res.returncode == 0 and res.stderr == "" and elapsed >= 1.5
            and not state.exists())


def test_held_lock_blocks_the_update_then_skips(tmp_path):
    """Deterministic red-before: the unlocked hook writes at once (file exists, ~0 s)."""
    assert _held_lock_scenario(HOOK, tmp_path)


def test_held_lock_mutant_without_atomic_io_is_caught(tmp_path):
    copy_dir = tmp_path / "copy"
    copy_dir.mkdir()
    project = tmp_path / "proj"
    project.mkdir()
    assert not _held_lock_scenario(plain_copy(HOOK, copy_dir), project)


@pytest.mark.serial
def test_parallel_reads_are_all_recorded(tmp_path):
    """16 parallel reads, one trial. Post-fix deterministic; red-before is probabilistic
    (7 of 8 lost in the audit run), the held-lock test is the gating red."""
    env = hook_env(tmp_path, CK_STATE_LOCK_TIMEOUT=30)
    results = run_parallel(HOOK, [_read(i) for i in range(16)], env)
    assert all(r.returncode == 0 and r.stderr == "" for r in results)
    state = json.loads(_state_file(tmp_path).read_text())
    assert state["paths"][TARGET]["reads"] == 16


def _timeout_of(monkeypatch, value):
    spec = importlib.util.spec_from_file_location("rd_timeout", str(HOOK))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if value is None:
        monkeypatch.delenv("CK_STATE_LOCK_TIMEOUT", raising=False)
    else:
        monkeypatch.setenv("CK_STATE_LOCK_TIMEOUT", value)
    return module._lock_timeout()


@pytest.mark.parametrize("value,expected", [
    (None, 2.0), ("abc", 2.0), ("", 2.0), ("-5", 0.1), ("0", 0.1), ("1.5", 1.5),
    ("9999", 30.0), ("1e9", 30.0)])
def test_lock_timeout_parse_and_clamp(monkeypatch, value, expected):
    """CK_STATE_LOCK_TIMEOUT: bad value -> 2.0, negative -> 0.1, huge -> 30."""
    assert _timeout_of(monkeypatch, value) == expected
