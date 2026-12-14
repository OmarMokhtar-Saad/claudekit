"""Mutation pins and size-cap cases for dod-stop-gate.py: each mutant flips a verdict."""
import itertools

import pytest
from _dod_stop_fixtures import (
    HOOK,
    bash,
    big_transcript,
    edit,
    filler,
    load_hook,
    mutant_hook,
    red,
    result,
    run_hook,
    usage_record,
    write_transcript,
)

STD = {"ECC_HOOK_PROFILE": "standard"}

# name -> (transcript lines, extra payload keys, run_hook options)
SCENARIOS = {
    "stop_active": ([edit()], {"stop_hook_active": True}, {}),
    "minimal": ([edit()], {}, {"profile": "minimal"}),
    "ordering": ([bash("pytest"), result("b1"), edit()], {}, {}),
    "is_error": ([edit(), bash("pytest"), result("b1", "boom", True)], {}, {}),
    "exit_code": ([edit(), bash("pytest"), result("b1", "Exit code 1")], {}, {}),
    "hot": ([edit(), usage_record(130000)], {}, {"warn": 120000}),
    "passing": ([edit(), bash("pytest"), result("b1")], {}, {}),
    "test_then_lint": ([edit(), bash("pytest", "b1"), result("b1", "boom", True),
                        bash("ruff check .", "b2"), result("b2")], {}, {}),
    "test_fail_then_pass": ([edit(), bash("pytest", "b1"), result("b1", "boom", True),
                             bash("pytest", "b2"), result("b2")], {}, {}),
}

# id -> (anchor, replacement, scenario, baseline exit, mutant exit)
MUTANTS = {
    "M1": ('if payload.get("stop_hook_active") or payload.get("stopHookActive"):',
           "if False:", "stop_active", 0, 2),
    "M2": ('if (env.get("ECC_HOOK_PROFILE") or "").strip().lower() == "minimal":',
           "if False:", "minimal", 0, 2),
    "M3": ("after = [r for r in receipts if r[0] > last_edit]",
           "after = [r for r in receipts if r[0] > -1]", "ordering", 2, 0),
    "M4": ('if block.get("is_error") is True:', "if False:", "is_error", 2, 0),
    "M5": ('if re.match(r"Exit code [1-9][0-9]*", text):', "if False:", "exit_code", 2, 0),
    "M7": ("if context_hot(path):", "if False:", "hot", 0, 2),
    "M8": ("if not after or latest_failed or test_failed:", "if True:", "passing", 0, 2),
    "M9": ("test_failed = bool(tests) and tests[-1][1] in failed",
           "test_failed = False", "test_then_lint", 2, 0),
    "M10": ("test_failed = bool(tests) and tests[-1][1] in failed",
            "test_failed = bool(tests) and tests[0][1] in failed",
            "test_fail_then_pass", 0, 2),
    "M11": ('return "test"', 'return "lint"', "test_then_lint", 2, 0),
}


def _run(directory, hook, name):
    lines, payload, opts = SCENARIOS[name]
    path = write_transcript(directory, lines)
    return run_hook(dict(transcript_path=path, **payload), hook_path=hook, **opts)[0]


@pytest.mark.parametrize("mid", sorted(MUTANTS))
def test_mutant_flips_verdict(tmp_path, mid):
    old, new, name, before, after = MUTANTS[mid]
    assert _run(tmp_path, HOOK, name) == before
    assert _run(tmp_path, mutant_hook(tmp_path / "m", old, new), name) == after


def test_m6_tail_cap_mutant_flips_big_file_skip(tmp_path):
    path = big_transcript(tmp_path, edit_first=True)
    assert run_hook({"transcript_path": path}) == (0, "")
    hook = mutant_hook(tmp_path / "m", "TAIL_BYTES = 8 * 1024 * 1024",
                       "TAIL_BYTES = 64 * 1024 * 1024")
    assert run_hook({"transcript_path": path}, hook_path=hook)[0] == 2


def test_c14_edit_inside_window_blocks(tmp_path):
    path = big_transcript(tmp_path, edit_first=False)
    assert run_hook({"transcript_path": path})[0] == 2


@pytest.mark.parametrize("delta,expected", [(10, 2), (-5, 0)])
def test_c15_fragment_is_dropped_unparsed(tmp_path, delta, expected):
    mod = load_hook()
    edit_line = edit()
    path = write_transcript(tmp_path, filler(1, 200) + [edit_line])
    size = len(edit_line) + 1 + delta

    def reader(p):
        return mod.read_tail(p, tail_bytes=size)

    code, _ = mod.decide({"transcript_path": path}, STD, reader, lambda p: False, lambda: 0.0)
    assert code == expected


def test_c16_deadline_overrun_fails_open(tmp_path):
    mod = load_hook()
    path = red(tmp_path, filler(3, 10))
    ticks = itertools.chain([0.0, 0.0], itertools.repeat(mod.DEADLINE_S + 1))
    code, _ = mod.decide({"transcript_path": path}, STD, mod.read_tail, lambda p: False,
                         lambda: next(ticks))
    assert code == 0
