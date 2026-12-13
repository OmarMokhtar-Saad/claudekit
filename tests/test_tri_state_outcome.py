"""Classifier rules, CLI and input handling."""

import json
import time

import pytest
from helpers_outcome import load_script, run_cli

tri = load_script("tri_state_outcome")


def _o(code, text):
    return tri.classify(code, text)["outcome"]


def test_pytest_rc5_no_tests_is_unmeasured():
    assert _o(5, "=== no tests ran in 0.01s ===") == "unmeasured"


@pytest.mark.parametrize("rc", [1, 2])
def test_collection_error_is_fail(rc):
    res = tri.classify(rc, "=== 1 error in 0.2s ===")
    assert res["outcome"] == "fail"
    assert "errors>0" in res["reasons"][0]


def test_usage_error_rc4_is_unmeasured():
    assert _o(4, "ERROR: file or directory not found: x") == "unmeasured"


def test_coverage_gate_failure_is_unmeasured_with_hint():
    text = "FAIL Required test coverage of 90% not reached\n=== 5 passed in 1.0s ==="
    res = tri.classify(1, text)
    assert res["outcome"] == "unmeasured"
    assert "non-test gate" in res["reasons"][0]
    assert "--cov-fail-under" in res["reasons"][0] and "--no-cov" in res["reasons"][0]


def test_crash_after_summary_and_signal():
    assert _o(139, "=== 5 passed in 1.0s ===") == "unmeasured"
    res = tri.classify(-11, "=== 5 passed in 1.0s ===")
    assert res["outcome"] == "unmeasured" and "signal" in res["reasons"][0]


def test_timeout_partial_pass_is_unmeasured():
    assert _o(None, "=== 5 passed in 1.0s ===") == "unmeasured"


def test_timeout_with_partial_failure_is_fail():
    # pins rule order: rule 1 (failed>0) runs before rule 2 (no exit code)
    assert _o(None, "=== 1 failed, 4 passed in 1.0s ===") == "fail"


def test_swallowed_rc_cannot_hide_red():
    assert _o(0, "=== 1 failed, 4 passed in 1.0s ===") == "fail"


def test_empty_and_garbage_rc0_unmeasured():
    assert _o(0, "") == "unmeasured"
    assert _o(0, "hello world") == "unmeasured"


def test_clean_pass():
    assert _o(0, "=== 3 passed in 0.1s ===") == "pass"


def test_require_passed():
    text = "=== 3 passed in 0.1s ==="
    assert run_cli("tri_state_outcome.py", text, "--exit-code", "0", "--require-passed", "5").returncode == 2
    assert run_cli("tri_state_outcome.py", text, "--exit-code", "0", "--require-passed", "3").returncode == 0


def test_cli_exit_codes():
    text = "3 passed in 0.1s"
    no_rc = run_cli("tri_state_outcome.py", text)
    assert no_rc.returncode == 2 and "no exit code" in json.loads(no_rc.stdout)["reasons"][0]
    assert run_cli("tri_state_outcome.py", text, "--exit-code", "0").returncode == 0
    assert run_cli("tri_state_outcome.py", "", "--exit-code", "0").returncode == 2
    assert run_cli("tri_state_outcome.py", "", "--file", "/nonexistent-ck-p7").returncode == 2


def test_cli_file_failing_log(tmp_path):
    log = tmp_path / "t.log"
    log.write_text("=== 1 failed in 0.1s ===")
    assert run_cli("tri_state_outcome.py", "", "--file", str(log), "--exit-code", "1").returncode == 1


def test_long_line_truncated_before_matching():
    assert _o(0, "x" * 2500 + " 3 passed in 0.1s") == "unmeasured"


def test_tail_window_keeps_the_end():
    filler = "y" * 300_000
    assert _o(0, "3 passed in 0.1s\n" + filler) == "unmeasured"
    assert _o(0, filler + "\n3 passed in 0.1s") == "pass"


def test_one_megabyte_line_is_fast():
    start = time.time()
    tri.classify(0, "z" * 1_000_000)
    assert time.time() - start < 1.0
