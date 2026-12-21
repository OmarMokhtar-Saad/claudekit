import sys, time
SRC = sys.argv[1]
sys.path.insert(0, SRC + "/.claude/operations/scripts")
import importlib.util
spec = importlib.util.spec_from_file_location("fc", SRC + "/.claude/operations/scripts/failure-classify.py")
fc = importlib.util.module_from_spec(spec); spec.loader.exec_module(fc)

CASES = [
    ("assert", "E   assert 1 == 2", None),
    ("assert + connection refused text", "E   assert resp.status == 200\nConnection refused", None),
    ("ENOSPC", "OSError: [Errno 28] No space left on device", None),
    ("ENOSPC + TypeError in teardown", "TypeError: x\nNo space left on device", None),
    ("killed oom", "Killed\n", 137),
    ("segfault", "Segmentation fault: 11", 139),
    ("java oom", "java.lang.OutOfMemoryError: Java heap space", 1),
    ("docker daemon", "docker: error during connect: Cannot connect to the Docker daemon", 1),
    ("401", "HTTP 401 Unauthorized", 1),
    ("ssh", "ssh: connect to host github.com port 22: Operation timed out", 255),
    ("pip no net", "WARNING: Retrying ... NewConnectionError ... Name or service not known", 1),
    ("disk quota", "Disk quota exceeded", 1),
    ("ModuleNotFoundError", "ModuleNotFoundError: No module named 'foo'", 1),
    ("npm 404", "npm ERR! 404 Not Found - GET https://registry.npmjs.org/x", 1),
    ("KeyError HOME env", "KeyError: 'HOME'", 1),
    ("name in file path flaky", "tests/flaky_helpers.py:3: AssertionError", None),
    ("status 127 nothing", "", 127),
    ("status 1 nothing", "", 1),
    ("empty", "", None),
    ("RERUN", "RERUN tests/a.py::t", 1),
    ("make error", "make: *** [all] Error 2", 2),
    ("TS", "src/a.ts(1,1): error TS2304: Cannot find name", 2),
    ("javac", "A.java:3: error: cannot find symbol", 1),
    ("rust missing linker", "error: linker `cc` not found", 101),
    ("go build", "./main.go:5:2: undefined: foo", 2),
    ("EPERM + EACCES", "EACCES: permission denied, open '/x'", 1),
    ("rate limit text in test name", "test_rate_limit_applies PASSED\nFAILED test_x - assert", 1),
    ("rate limit with assertion", "AssertionError: rate limit\n", 1),
]
for name, text, st in CASES:
    r = fc.classify(text, st)
    print("%-38s -> %-12s %-12s %-10s %s" % (name, r["class"], r["category"], r["action"], r["also_non_product"]))

adv = [
    ("long : error: repeat", ": error: " * 220),
    ("long x", "x" * 2000000),
    ("many lines", ("E " + "a" * 100 + "\n") * 5000),
    ("linker", "linker " + "x " * 20000),
    ("engine", 'The engine "' + '"' * 100000),
    ("flaky chain", "flaky" * 100000),
    ("go got want", "a.go:1: " + "got " * 50000),
]
for n, t in adv:
    s = time.time(); fc.classify(t, 1); print("%-22s %.3fs" % (n, time.time() - s))
