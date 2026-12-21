import importlib.util, sys, json
SRC = sys.argv[1]
sys.path.insert(0, SRC + "/.claude/operations/scripts")
import tri_state_outcome as t

CASES = [
    ("pytest ok", 0, "===== 3 passed in 0.1s ====="),
    ("pytest q ok", 0, "3 passed in 0.10s"),
    ("pytest fail", 1, "1 failed, 2 passed in 0.1s"),
    ("pytest fail but rc0", 0, "1 failed, 2 passed in 0.1s"),
    ("pytest rc1 only passes", 1, "3 passed in 0.1s"),
    ("pytest warnings", 0, "3 passed, 2 warnings in 0.1s"),
    ("pytest xfail", 0, "2 passed, 1 xfailed in 0.1s"),
    ("pytest only xfail", 0, "1 xfailed in 0.1s"),
    ("pytest only skipped", 0, "3 skipped in 0.1s"),
    ("pytest xpassed strict?", 1, "1 failed, 1 xpassed in 0.1s"),
    ("pytest deselected", 5, "no tests ran in 0.01s"),
    ("pytest 1 error", 2, "1 passed, 1 error in 0.1s"),
    ("pytest interrupted", 2, "Interrupted: 1 error during collection\n==== 1 error in 0.1s ===="),
    ("pytest summary then 2nd run fail", 1, "3 passed in 0.1s\n1 failed in 0.1s"),
    ("pytest fail then 2nd run pass rc0", 0, "1 failed in 0.1s\n3 passed in 0.1s"),
    ("embedded fake pass in output, real crash", 1, "print: 99 passed in 0.1s\nSegmentation fault"),
    ("embedded fake pass, rc0, but 0 tests real", 0, "echo '5 passed in 1s'\n"),
    ("fake summary then no summary rc0", 0, "log line: 5 passed in 1s\nrunning other things\n"),
    ("pytest subtests/ rerun", 0, "1 passed, 1 rerun in 0.1s"),
    ("pytest 3 passed 1 failed order", 1, "3 passed, 1 failed in 1s"),
    ("pytest  failed w/ rerun", 1, "1 failed, 1 rerun in 1s"),
    ("unittest ok", 0, "Ran 3 tests in 0.1s\n\nOK"),
    ("unittest skipped all", 0, "Ran 3 tests in 0.1s\n\nOK (skipped=3)"),
    ("unittest fail", 1, "Ran 3 tests in 0.1s\n\nFAILED (failures=1)"),
    ("unittest expected failures", 0, "Ran 2 tests in 0.1s\n\nOK (expected failures=2)"),
    ("jest ok", 0, "Tests:       4 passed, 4 total"),
    ("jest fail", 1, "Tests:       1 failed, 4 passed, 5 total"),
    ("jest todo only", 0, "Tests:       2 todo, 2 total"),
    ("vitest", 0, "      Tests  4 passed (4)"),
    ("vitest fail", 1, "      Tests  1 failed | 4 passed (5)"),
    ("cargo ok", 0, "test result: ok. 3 passed; 0 failed; 1 ignored; 0 measured; 0 filtered out"),
    ("cargo fail", 101, "test result: FAILED. 2 passed; 1 failed; 0 ignored"),
    ("cargo multi", 0, "test result: ok. 0 passed; 0 failed; 0 ignored\ntest result: ok. 3 passed; 0 failed; 0 ignored"),
    ("go ok pkgs", 0, "ok  \tpkg/a\t0.1s\nok  \tpkg/b\t0.2s"),
    ("go no tests", 0, "?   \tpkg/a\t[no test files]"),
    ("go fail", 1, "--- FAIL: TestX (0.00s)\nFAIL\nFAIL\tpkg/a\t0.1s"),
    ("mocha ok", 0, "  3 passing (10ms)"),
    ("mocha fail", 1, "  2 passing (10ms)\n  1 failing"),
    ("rspec ok", 0, "3 examples, 0 failures"),
    ("rspec fail", 1, "3 examples, 1 failure"),
    ("tap ok", 0, "1..3\nok 1\nok 2\nok 3"),
    ("maven ok", 0, "Tests run: 5, Failures: 0, Errors: 0, Skipped: 0\nBUILD SUCCESS"),
    ("maven fail", 1, "Tests run: 5, Failures: 1, Errors: 0, Skipped: 0\nBUILD FAILURE"),
    ("gradle", 0, "BUILD SUCCESSFUL in 3s"),
    ("dotnet ok", 0, "Passed!  - Failed:     0, Passed:     5, Skipped:     0, Total:     5"),
    ("dotnet fail", 1, "Failed!  - Failed:     1, Passed:     4, Skipped:     0, Total:     5"),
    ("empty", 0, ""),
    ("None exit", None, "3 passed in 0.1s"),
    ("neg exit", -9, "3 passed in 0.1s"),
    ("ansi pytest", 0, "\x1b[32m3 passed\x1b[0m in 0.1s"),
    ("CRLF pytest", 0, "3 passed in 0.1s\r\n"),
    ("unicode digit", 0, "٣ passed in 0.1s"),
    ("huge 1MB then summary", 0, "x\n" * 600000 + "3 passed in 0.1s"),
    ("huge line", 0, "y" * 5000000 + "\n3 passed in 0.1s"),
    ("summary then 300k trailing lines", 0, "3 passed in 0.1s\n" + "z\n" * 150000),
    ("fail summary pushed out of tail", 1, "1 failed in 1s\n" + "z\n" * 150000 + "teardown"),
]
for name, rc, text in CASES:
    try:
        r = t.classify(rc, text)
        print("%-45s rc=%-5s -> %-10s p=%s f=%s e=%s s=%s %s" % (name, rc, r["outcome"], r["passed"], r["failed"], r["errors"], r["skipped"], r["reasons"][:1]))
    except Exception as e:
        print("%-45s rc=%-5s -> EXC %r" % (name, rc, e))
