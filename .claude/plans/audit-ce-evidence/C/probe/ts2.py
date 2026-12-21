import sys
SRC = sys.argv[1]
sys.path.insert(0, SRC + "/.claude/operations/scripts")
import tri_state_outcome as t

CASES = [
    ("pytest9 subtests", 0, "===== 5 passed, 1 subtests passed in 1s ====="),
    ("pytest9 subtests failed", 1, "===== 5 passed, 2 subtests failed in 1s ====="),
    ("pytest9 only subtests", 0, "===== 2 subtests passed in 1s ====="),
    ("pytest mixed everything", 0, "5 passed, 1 skipped, 2 xfailed, 1 xpassed, 3 warnings in 1s"),
    ("pytest deselected passed", 0, "1 passed, 4 deselected in 1s"),
    ("pytest failed + errors", 1, "1 failed, 1 passed, 2 errors in 1s"),
    ("-rA names contain failed", 0, "PASSED tests/t.py::test_x_failed\n3 passed in 1s"),
    ("name line looks like summary", 0, "tests/t.py::test_a PASSED\n1 failed in 3s was the previous run\n3 passed in 1s"),
    ("duration w/ minutes", 0, "3 passed in 62.1s (0:01:02)"),
    ("pytest-xdist summary", 0, "[gw0] PASSED a\n3 passed in 1s"),
    ("pytest only 'N passed' no 'in'", 0, "3 passed"),
    ("pytest 'passed' alone", 0, "all tests passed in 1s"),
    ("pytest word", 0, "no tests ran in 0.00s\n3 passed in 1s"),
    ("tail contains failures= in unittest output", 0, "Ran 2 tests in 0.0s\n\nOK"),
    ("unittest verbose subtests", 1, "Ran 4 tests in 0.1s\n\nFAILED (failures=1, errors=1, skipped=1)"),
    ("unittest unexpected success", 1, "Ran 2 tests in 0.1s\n\nFAILED (unexpected successes=1)"),
    ("unittest OK unexpected", 0, "Ran 2 tests in 0.1s\n\nOK (unexpected successes=1)"),
    ("jest suites then tests", 0, "Test Suites: 1 passed, 1 total\nTests:       3 passed, 3 total"),
    ("jest suite fail no tests fail", 1, "Test Suites: 1 failed, 1 total\nTests:       0 total"),
    ("jest suite fail w/ pass", 1, "Test Suites: 1 failed, 1 passed, 2 total\nTests:       3 passed, 3 total"),
    ("go test -v mixed", 1, "--- PASS: TestA\n--- FAIL: TestB\nFAIL\tpkg\t0.1s"),
    ("go v pass but pkg fail build", 1, "--- PASS: TestA\nFAIL\tpkg [build failed]"),
    ("go panic", 1, "--- PASS: TestA\npanic: boom\nFAIL\tpkg\t0.1s"),
    ("cargo compile fail", 101, "error[E0425]: cannot find value"),
    ("cargo ignored only", 0, "test result: ok. 0 passed; 0 failed; 3 ignored"),
    ("cargo fail then rc0?", 0, "test result: FAILED. 0 passed; 1 failed; 0 ignored"),
]
for name, rc, text in CASES:
    try:
        r = t.classify(rc, text)
        print("%-40s rc=%-5s -> %-10s p=%s f=%s e=%s s=%s %s" % (name, rc, r["outcome"], r["passed"], r["failed"], r["errors"], r["skipped"], r["reasons"][:1]))
    except Exception as e:
        print("%-40s rc=%-5s -> EXC %r" % (name, rc, e))
