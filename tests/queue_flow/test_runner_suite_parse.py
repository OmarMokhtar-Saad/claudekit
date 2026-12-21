"""failed_tests / summary parsing for xdist and two-pass logs (exact fixture text)."""
from __future__ import annotations

from claudekit.queue.runner_passes import finalize_exit, summary_count
from claudekit.queue.runner_work import TAIL_BYTES, failed_tests

RULE = "=========================== short test summary info ============================"
A, C, D = "tests/test_a.py::test_one", "tests/test_c.py::test_three", "tests/test_d.py::test_crash"


def write(tmp_path, text):
    log = tmp_path / "suite.log"
    log.write_text(text, encoding="utf-8")
    return log


def test_xdist_progress_lines_are_ignored_summary_lines_win(tmp_path):
    log = write(tmp_path, "\n".join([
        f"[gw0] [ 12%] FAILED {A}", "[gw1] [ 40%] PASSED tests/test_b.py::test_two", RULE,
        f"FAILED {A} - AssertionError: boom", f"ERROR {C} - OSError: nope",
        f"FAILED {D} - worker 'gw2' crashed while running '{D}'", ""]))
    assert failed_tests(log) == [A, C, D]


def test_internal_error_lists_nothing(tmp_path):
    log = write(tmp_path, 'INTERNALERROR> Traceback (most recent call last):\n'
                          'INTERNALERROR>   File "x.py", line 1, in y\n')
    assert failed_tests(log) == []


def test_two_pass_log_lists_both_passes_in_order(tmp_path):
    first = f"{RULE}\nFAILED {A} - x\n1 failed in 1.00s\n"
    log = write(tmp_path, first + "FAILED tests/test_s.py::test_serial - y\n")
    assert failed_tests(log, (0, len(first))) == [A, "tests/test_s.py::test_serial"]


def test_big_pass_two_does_not_push_pass_one_out(tmp_path):
    first = f"{RULE}\nFAILED {A} - x\n1 failed in 1.00s\n"
    filler = "x" * 59 + "\n"
    second = filler * (TAIL_BYTES // 60 + 2000) + "FAILED tests/test_s.py::test_serial - y\n"
    log = write(tmp_path, first + second)
    assert len(second.encode()) > TAIL_BYTES
    assert failed_tests(log, (0, len(first))) == [A, "tests/test_s.py::test_serial"]
    assert failed_tests(log) == ["tests/test_s.py::test_serial"]


def test_offset_zero_is_a_real_offset(tmp_path):
    log = write(tmp_path, f"FAILED {A} - x\n")
    assert failed_tests(log, (0,)) == [A]


def test_summary_count_and_finalize_edges():
    assert summary_count("1 failed, 2 passed, 3 deselected in 1.5s") == 3
    assert summary_count("no tests ran in 0.01s") == 0
    assert summary_count("nothing here") is None
    assert finalize_exit([5, 5], [0, 0], 125) == 5
    assert finalize_exit([0, 0], [None, 4], 125) == 125
