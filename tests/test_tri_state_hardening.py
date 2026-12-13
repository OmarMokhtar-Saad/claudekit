"""Hardening tests: ANSI, pytest 9 subtests, TAP-vs-Go, unittest, maven-vs-jest."""

import pytest
from helpers_outcome import load_script

tso = load_script("tri_state_outcome")
op = load_script("outcome_parsers")


def test_ansi_colored_pytest_parses():
    r = tso.classify(0, "\x1b[32m3 passed\x1b[0m\x1b[32m in 0.01s")
    assert r["outcome"] == "pass" and r["passed"] == 3
    r = tso.classify(1, "\x1b[31m1 failed\x1b[0m, \x1b[32m2 passed\x1b[0m\x1b[31m in 0.10s\x1b[0m")
    assert r["outcome"] == "fail" and r["failed"] == 1


def test_pytest9_subtests_line_parses():
    r = tso.classify(0, "=== 2 passed, 3 subtests passed in 0.5s ===")
    assert r["outcome"] == "pass" and r["passed"] == 2
    r = tso.classify(1, "=== 2 passed, 1 subtests failed in 0.5s ===")
    assert r["outcome"] == "fail" and r["failed"] == 1


def test_tap_is_not_parsed_as_go():
    assert op.parse_all(["ok 1 - a", "not ok 2 - b"]) == (None, None)
    r = tso.classify(1, "ok 1 - a\nnot ok 2 - b\n")
    assert r["outcome"] == "unmeasured"
    assert not any("non-test gate failed" in x for x in r["reasons"])
    assert tso.classify(0, "ok 1 - a\nnot ok 2 - b\n")["outcome"] == "unmeasured"
    assert tso.classify(0, "ok  \tpkg\t0.01s")["outcome"] == "pass"


def test_unittest_unexpected_success_is_fail():
    r = tso.classify(1, "Ran 4 tests in 0.1s\n\nFAILED (unexpected successes=1)\n")
    assert r["outcome"] == "fail" and r["failed"] == 1


def test_maven_tests_run_line_is_not_jest():
    line = "Tests run: 5, Failures: 1, Errors: 0, Skipped: 0"
    assert op.parse_all([line]) == (None, None)
    r = tso.classify(1, line)
    assert r["reasons"] == ["rc 1 with no passed test: no recognised test summary"]
    assert op.parse_all(["Tests:       1 failed, 4 passed, 5 total"]) == (
        "jest", op.Counts(4, 1, 0, 0))


@pytest.mark.parametrize("line", [
    "Tests  run: 5, Failures: 1", "Tests   run: 5, Failures: 1",
    "Tests:  run: 5", "  Tests\trun: 5, Failures: 1",
])
def test_maven_tests_run_multi_space_is_not_jest(line):
    assert op.parse_all([line]) == (None, None)


def test_vitest_two_space_form_still_parses():
    assert op.parse_all(["Tests  1 failed | 4 passed (7)"]) == ("jest", op.Counts(4, 1, 0, 0))
