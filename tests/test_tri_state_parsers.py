"""Per-runner matrix: real-shaped output -> outcome, passed, skipped."""

import pytest
from helpers_outcome import load_script
from helpers_outcome_fixtures import FIXTURES

tri = load_script("tri_state_outcome")


@pytest.mark.parametrize("fx", FIXTURES, ids=lambda f: f.kind + "-" + f.name)
def test_fixture_matrix(fx):
    res = tri.classify(fx.rc, fx.text)
    assert res["outcome"] == fx.outcome, res
    assert res["passed"] == fx.passed
    assert res["skipped"] == fx.skipped


def test_fail_fixtures_report_failed_count():
    # kills: parser that loses the failed count (go reports 0 passed, 1 failed)
    for fx in (f for f in FIXTURES if f.outcome == "fail"):
        assert tri.classify(fx.rc, fx.text)["failed"] >= 1, fx


def test_vitest_test_files_line_not_read_as_tests():
    # kills: parser reading the `Test Files` line instead of `Tests`
    text = " Test Files  1 passed (1)\n      Tests  1 failed | 2 passed (3)"
    res = tri.classify(0, text)
    assert res["outcome"] == "fail" and res["failed"] == 1 and res["passed"] == 2


def test_cargo_sums_every_binary():
    text = (
        "test result: ok. 2 passed; 0 failed; 0 ignored\n"
        "test result: ok. 3 passed; 0 failed; 1 ignored\n"
    )
    res = tri.classify(0, text)
    assert (res["passed"], res["skipped"]) == (5, 1)


def test_unittest_expected_failures_not_passed():
    res = tri.classify(0, "Ran 3 tests in 0.1s\n\nOK (expected failures=1)\n")
    assert res["passed"] == 2


def test_pytest_xfail_and_deselected_never_counted_as_passed():
    res = tri.classify(0, "=== 1 passed, 2 xfailed, 4 deselected in 0.1s ===")
    assert res["passed"] == 1 and res["outcome"] == "pass"
