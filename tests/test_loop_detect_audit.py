"""loop-detect audit: A-F18 (locked state update) and LD5 (key order does not matter)."""

import json
import time

import pytest
from audit_state_helpers import (
    HOOKS,
    hold_lock,
    hook_env,
    mutant_copy,
    plain_copy,
    run_parallel,
    run_py,
)

HOOK = HOOKS / "loop-detect.py"


def _call(command="ls", session="s1"):
    return json.dumps({"session_id": session, "tool_name": "Bash",
                       "tool_input": {"command": command}})


def _state_file(project):
    return project / ".claude" / "runtime" / "loop-detect-s1.json"


def _held_lock_scenario(hook, project):
    state = _state_file(project)
    state.parent.mkdir(parents=True, exist_ok=True)
    with hold_lock(state, 6.0):
        start = time.monotonic()
        res = run_py(hook, _call(), hook_env(project))
        elapsed = time.monotonic() - start
    return (res.returncode == 0 and res.stderr == "" and res.stdout == ""
            and elapsed >= 1.5 and not state.exists())


def test_held_lock_skips_silently(tmp_path):
    """Deterministic red-before: the unlocked hook writes at once."""
    assert _held_lock_scenario(HOOK, tmp_path)


def test_held_lock_mutant_without_atomic_io_is_caught(tmp_path):
    copy_dir = tmp_path / "copy"
    copy_dir.mkdir()
    project = tmp_path / "proj"
    project.mkdir()
    assert not _held_lock_scenario(plain_copy(HOOK, copy_dir), project)


@pytest.mark.serial
def test_parallel_identical_calls_advise_exactly_once(tmp_path):
    """Post-fix deterministic (one trial, lock serializes); red-before is probabilistic."""
    env = hook_env(tmp_path, CK_STATE_LOCK_TIMEOUT=30)
    results = run_parallel(HOOK, [_call()] * 6, env)
    assert sum(1 for r in results if r.stdout.strip()) == 1
    assert len(json.loads(_state_file(tmp_path).read_text())["calls"]) == 6


@pytest.mark.serial
def test_parallel_distinct_calls_are_all_recorded(tmp_path):
    env = hook_env(tmp_path, CK_STATE_LOCK_TIMEOUT=30)
    results = run_parallel(HOOK, [_call("cmd-%d" % i) for i in range(16)], env)
    assert all(r.returncode == 0 for r in results)
    assert len(json.loads(_state_file(tmp_path).read_text())["calls"]) == 16


def _key_order_scenario(hook, project):
    ab = ('{"session_id":"s1","tool_name":"Bash","tool_input":{"a":1,"b":2}}')
    ba = ('{"session_id":"s1","tool_name":"Bash","tool_input":{"b":2,"a":1}}')
    env = hook_env(project)
    outs = [run_py(hook, p, env).stdout for p in (ab, ba, ab)]
    return bool(outs[2].strip()) and not outs[0].strip() and not outs[1].strip()


def test_key_order_does_not_change_the_key(tmp_path):
    """LD5: A,B,A with different wire key order is still three identical calls."""
    assert _key_order_scenario(HOOK, tmp_path)


def test_key_order_mutant_is_caught(tmp_path):
    mutant = mutant_copy(HOOK, tmp_path, "sort_keys=True", "sort_keys=False")
    project = tmp_path / "proj"
    project.mkdir()
    assert not _key_order_scenario(mutant, project)
