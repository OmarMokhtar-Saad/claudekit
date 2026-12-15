"""memory-budget gap tests MB2 (80% boundary), MB3 (session cap), MB4 (byte growth)."""

import json

import pytest
from audit_state_helpers import HOOKS, mb_event, mb_index, mutant_copy

HOOK = HOOKS / "memory-budget.py"


def _dirs(root, name):
    base = root / name
    base.mkdir()
    return base, base / "state"


def sc_boundary(hook, root):
    """MB2: exactly 80% (160 of 200 lines) warns; 159 does not."""
    at, st_at = _dirs(root, "at")
    below, st_below = _dirs(root, "below")
    loud = mb_event(hook, "SessionStart", mb_index(at, 160), st_at)
    quiet = mb_event(hook, "SessionStart", mb_index(below, 159), st_below)
    return "near the cut" in loud.stdout and quiet.stdout.strip() == ""


def sc_capped(hook, root):
    """MB3: the state file keeps at most KEEP_SESSIONS entries, oldest dropped."""
    base, state = _dirs(root, "cap")
    state.mkdir(mode=0o700)
    (state / "state.json").write_text(json.dumps({"s%d" % i: [1, 1] for i in range(250)}))
    mb_event(hook, "SessionStart", mb_index(base, 160), state, session="new")
    data = json.loads((state / "state.json").read_text())
    return (len(data) <= 200 and "new" in data and "s0" not in data and "s249" in data)


def sc_only_bytes(hook, root):
    """MB4: Stop nudges when only the byte size grew (same line count)."""
    base, state = _dirs(root, "bytes")
    mem = mb_index(base, 170, width=10)
    mb_event(hook, "SessionStart", mem, state)
    mb_index(base, 170, width=12)
    return "systemMessage" in mb_event(hook, "Stop", mem, state).stdout


SCENARIOS = [
    ("mb2", sc_boundary, "lines * 100 >= INDEX_CUT_LINES * pct",
     "lines * 100 > INDEX_CUT_LINES * pct"),
    ("mb3", sc_capped, "state = dict(list(state.items())[-KEEP_SESSIONS:])",
     "state = dict(list(state.items()))"),
    ("mb4", sc_only_bytes, "lines > prev[0] or size > prev[1]", "lines > prev[0]"),
]


def test_warn_boundary_is_inclusive(tmp_path):
    assert sc_boundary(HOOK, tmp_path)


def test_state_is_capped_at_keep_sessions(tmp_path):
    assert sc_capped(HOOK, tmp_path)


def test_stop_nudges_when_only_bytes_grew(tmp_path):
    assert sc_only_bytes(HOOK, tmp_path)


@pytest.mark.parametrize("name,scenario,old,new", SCENARIOS, ids=[s[0] for s in SCENARIOS])
def test_mutants_are_caught(tmp_path, name, scenario, old, new):
    real_root = tmp_path / "real"
    real_root.mkdir()
    assert scenario(HOOK, real_root), "real hook fails its own scenario"
    copy_dir = tmp_path / "copy"
    copy_dir.mkdir()
    mutant = mutant_copy(HOOK, copy_dir, old, new)
    mutant_root = tmp_path / "mutant"
    mutant_root.mkdir()
    assert not scenario(mutant, mutant_root), "mutant survived: %s" % new
