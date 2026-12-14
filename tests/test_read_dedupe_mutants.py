"""Red cases for read-dedupe.py: each mutant must fail its own scenario; the real hook passes."""

import json

import pytest
from read_dedupe_helpers import HOOK, edit, hints, mutant_copy, read, run_hook, state_rows

F = "/proj/a.py"


def _proj(tmp_path, name):
    path = tmp_path / name
    path.mkdir()
    return path


def sc_third_read_hints(proj, hook):
    return [bool(h) for h in hints(proj, [read(F)] * 3, hook=hook)] == [False, False, True]


def sc_every_third_only(proj, hook):
    return [bool(h) for h in hints(proj, [read(F)] * 5, hook=hook)] == [False, False, True,
                                                                        False, False]


def sc_write_clears(proj, hook):
    out = hints(proj, [read(F), read(F), edit(F, "Write"), read(F)], hook=hook)
    return out == [""] * 4


def sc_disjoint_silent(proj, hook):
    seq = [read(F, 1, 10), read(F, 20, 10), read(F, 40, 10)]
    return hints(proj, seq, hook=hook) == [""] * 3


def sc_sessions_isolated(proj, hook):
    hints(proj, [read(F)] * 2, session="s1", hook=hook)
    return hints(proj, [read(F)], session="s2", hook=hook) == [""]


def sc_stdout_is_json(proj, hook):
    hints(proj, [read(F)] * 2, hook=hook)
    result = run_hook(proj, *read(F), hook=hook)
    try:
        return "additionalContext" in json.loads(result.stdout)["hookSpecificOutput"]
    except ValueError:
        return False


def sc_exit_zero(proj, hook):
    hints_run = [run_hook(proj, *read(F), hook=hook) for _ in range(3)]
    return hints_run[-1].returncode == 0


def sc_rows_bounded(proj, hook):
    for _ in range(30):
        run_hook(proj, *read(F), hook=hook)
    return len(state_rows(proj, F)) <= 20


MUTANTS = [
    ("THRESHOLD = 2", "THRESHOLD = 99", sc_third_read_hints),
    ("EVERY = 3", "EVERY = 1", sc_every_third_only),
    ("paths.pop(key, None)  # WRITE-CLEARS", "pass  # WRITE-CLEARS", sc_write_clears),
    ("return left_start <= right_end and right_start <= left_end", "return True",
     sc_disjoint_silent),
    ('session = _safe(payload.get("session_id"))', 'session = "x"', sc_sessions_isolated),
    ('sys.stdout.write(_envelope(note) + "\\n")', 'sys.stdout.write(note + "\\n")',
     sc_stdout_is_json),
    ("sys.exit(main())", "sys.exit(main() or 1)", sc_exit_zero),
    ("MAX_ROWS = 20", "MAX_ROWS = 10**6", sc_rows_bounded),
]


@pytest.mark.parametrize("old,new,scenario", MUTANTS, ids=[m[2].__name__ for m in MUTANTS])
def test_mutant_is_caught_and_real_hook_passes(tmp_path, old, new, scenario):
    assert scenario(_proj(tmp_path, "real"), None), "real hook fails its own scenario"
    mutant = mutant_copy(tmp_path, old, new)
    assert not scenario(_proj(tmp_path, "mutant"), mutant), "mutant survived: %s" % new


def test_the_noop_guard_rejects_a_missing_anchor(tmp_path):
    with pytest.raises(AssertionError):
        mutant_copy(tmp_path, "THIS ANCHOR DOES NOT EXIST", "x")
    assert HOOK.exists()
