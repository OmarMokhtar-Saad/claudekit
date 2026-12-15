"""memory-budget input validation: A-F22 (warn pct), A-F23 (off switch), A-F26 (probe flag)."""

import pytest
from audit_state_helpers import HOOKS, hook_env, mb_event, mb_index, run_py

HOOK = HOOKS / "memory-budget.py"


@pytest.mark.parametrize("value", ["0", "-5", "101", "abc"])
def test_warn_pct_out_of_range_falls_back_to_default(tmp_path, value):
    """Depends on the open owner pick for A-F22 (fall back to 80 vs clamp to 1-100): this
    implements fall-back-to-80. If the owner picks clamp, only the 0/-5 expectations change."""
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    small = mb_index(tmp_path / "a", 10)
    big = mb_index(tmp_path / "b", 160)
    quiet = mb_event(HOOK, "SessionStart", small, tmp_path / "sa", CK_MEMORY_WARN_PCT=value)
    loud = mb_event(HOOK, "SessionStart", big, tmp_path / "sb", CK_MEMORY_WARN_PCT=value)
    assert quiet.returncode == 0 and quiet.stdout.strip() == ""
    assert "additionalContext" in loud.stdout


@pytest.mark.parametrize("value", ["OFF", "Off", " off "])
def test_budget_off_is_case_and_space_insensitive(tmp_path, value):
    mem = mb_index(tmp_path, 201)
    res = mb_event(HOOK, "SessionStart", mem, tmp_path / "s", CK_MEMORY_BUDGET=value)
    assert res.returncode == 0 and res.stdout == ""
    control = mb_event(HOOK, "SessionStart", mem, tmp_path / "s2", CK_MEMORY_BUDGET="on")
    assert "additionalContext" in control.stdout


@pytest.mark.parametrize("argv", [("--probe", "--memory-dir"),
                                  ("--probe", "--memory-dir", "--json")])
def test_probe_memory_dir_without_value(tmp_path, argv):
    res = run_py(HOOK, "", hook_env(tmp_path), args=argv)
    assert res.returncode == 2
    assert "usage" in res.stderr
    assert res.stdout == ""
