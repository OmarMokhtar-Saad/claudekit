"""Frozen runner outputs: (kind, name, rc, text, outcome, passed, skipped)."""

from typing import NamedTuple


class Fixture(NamedTuple):
    kind: str
    name: str
    rc: int
    text: str
    outcome: str
    passed: int
    skipped: int


_UT = "----------------------------------------------------------------------\n"
FIXTURES = (
    Fixture("pytest", "skips", 0, "..s\n==== 2 passed, 1 skipped in 0.1s ====", "pass", 2, 1),
    Fixture("pytest", "all-skipped", 0, "sss\n=== 3 skipped in 0.1s ===", "unmeasured", 0, 3),
    Fixture("pytest", "failing", 1, "FAILED t.py::a - x\n=== 1 failed, 2 passed in 0.1s ===", "fail", 2, 0),
    Fixture("pytest", "no-tests", 5, "=== no tests ran in 0.01s ===", "unmeasured", 0, 0),
    Fixture("unittest", "skips", 0, "Ran 3 tests in 0.001s\n\nOK (skipped=1)\n", "pass", 2, 1),
    Fixture("unittest", "all-skipped", 0, "Ran 3 tests in 0.001s\n\nOK (skipped=3)\n", "unmeasured", 0, 3),
    Fixture("unittest", "failing", 1, "Ran 3 tests in 0.1s\n\nFAILED (failures=1)\n", "fail", 2, 0),
    Fixture("unittest", "no-tests", 5, "Ran 0 tests in 0.000s\n\nNO TESTS RAN\n", "unmeasured", 0, 0),
    Fixture("jest", "skips", 0, "Tests:       1 skipped, 2 passed, 3 total", "pass", 2, 1),
    Fixture("jest", "all-skipped", 0, "Tests:       3 skipped, 3 total", "unmeasured", 0, 3),
    Fixture("jest", "failing", 1, "Tests:       1 failed, 2 passed, 3 total", "fail", 2, 0),
    Fixture("jest", "no-tests", 1, "No tests found, exiting with code 1", "unmeasured", 0, 0),
    Fixture("vitest", "skips", 0, " Test Files  1 passed (1)\n      Tests  1 skipped | 2 passed (3)", "pass", 2, 1),
    Fixture("vitest", "all-skipped", 0, " Test Files  1 skipped (1)\n      Tests  3 skipped (3)", "unmeasured", 0, 3),
    Fixture("vitest", "failing", 1, " Test Files  1 passed (1)\n      Tests  1 failed | 2 passed (3)", "fail", 2, 0),
    Fixture("vitest", "no-tests", 1, "No test files found, exiting with code 1", "unmeasured", 0, 0),
    Fixture("go", "skips", 0, "--- PASS: TestA (0.00s)\n--- PASS: TestB (0.00s)\n--- SKIP: TestC (0.00s)\nok  \tpkg\t0.01s", "pass", 2, 1),
    Fixture("go", "all-skipped", 0, "ok  \tpkg\t0.01s [no tests to run]", "unmeasured", 0, 0),
    Fixture("go", "failing", 1, "--- FAIL: TestA (0.00s)\nFAIL\nFAIL\tpkg\t0.01s", "fail", 0, 0),
    Fixture("go", "no-tests", 0, "?   \tpkg\t[no test files]", "unmeasured", 0, 0),
    Fixture("cargo", "skips", 0, "test result: ok. 2 passed; 0 failed; 1 ignored; 0 measured; 0 filtered out", "pass", 2, 1),
    Fixture("cargo", "all-skipped", 0, "test result: ok. 0 passed; 0 failed; 3 ignored; 0 measured", "unmeasured", 0, 3),
    Fixture("cargo", "failing", 101, "test result: FAILED. 2 passed; 1 failed; 0 ignored; 0 measured", "fail", 2, 0),
    Fixture("cargo", "no-tests", 0, "test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured", "unmeasured", 0, 0),
)
