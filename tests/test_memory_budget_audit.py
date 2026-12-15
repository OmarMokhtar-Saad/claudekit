"""memory-budget A-F25: the state update is serialized; Stop nudges once per growth."""

import json
import time

import pytest
from audit_state_helpers import (
    HOOKS,
    hold_lock,
    hook_env,
    mb_event,
    mb_index,
    plain_copy,
    run_parallel,
)

HOOK = HOOKS / "memory-budget.py"


def _held_lock_scenario(hook, tmp_path):
    mem = mb_index(tmp_path, 170)
    state = tmp_path / "state"
    state.mkdir(mode=0o700)
    with hold_lock(state / "state.json", 6.0):
        start = time.monotonic()
        res = mb_event(hook, "SessionStart", mem, state)
        elapsed = time.monotonic() - start
    return res.returncode == 0 and elapsed >= 1.5 and not (state / "state.json").exists()


def test_held_lock_skips_silently(tmp_path):
    """Deterministic red-before: the unlocked hook writes state.json at once."""
    assert _held_lock_scenario(HOOK, tmp_path)


def test_held_lock_mutant_without_atomic_io_is_caught(tmp_path):
    copy_dir = tmp_path / "copy"
    copy_dir.mkdir()
    project = tmp_path / "proj"
    project.mkdir()
    assert not _held_lock_scenario(plain_copy(HOOK, copy_dir), project)


@pytest.mark.serial
def test_parallel_session_starts_are_all_recorded(tmp_path):
    """16 parallel SessionStarts, one trial. Post-fix deterministic; red-before is
    probabilistic (11 of 12 lost in the audit run); the held-lock test is the gating red."""
    mem = mb_index(tmp_path, 170)
    state = tmp_path / "state"
    env = hook_env(tmp_path, CK_MEMORY_DIR=mem, CK_MEMORY_STATE_DIR=state,
                   CK_STATE_LOCK_TIMEOUT=30)
    payloads = [json.dumps({"hook_event_name": "SessionStart", "session_id": "p%d" % i})
                for i in range(16)]
    results = run_parallel(HOOK, payloads, env, args=("--event", "SessionStart"))
    assert all(r.returncode == 0 for r in results)
    assert len(json.loads((state / "state.json").read_text())) == 16


@pytest.mark.serial
def test_parallel_stops_nudge_exactly_once(tmp_path):
    mem = mb_index(tmp_path, 170)
    state = tmp_path / "state"
    assert mb_event(HOOK, "SessionStart", mem, state).returncode == 0
    mb_index(tmp_path, 175)
    env = hook_env(tmp_path, CK_MEMORY_DIR=mem, CK_MEMORY_STATE_DIR=state,
                   CK_STATE_LOCK_TIMEOUT=30)
    payload = json.dumps({"hook_event_name": "Stop", "session_id": "s1"})
    results = run_parallel(HOOK, [payload] * 8, env, args=("--event", "Stop"))
    assert sum(1 for r in results if "systemMessage" in r.stdout) == 1
