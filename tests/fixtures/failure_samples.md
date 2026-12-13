=== missing-binary-bash | expect=non_product/missing_binary | status=127 | source=captured ===
bash: nonexistent-tool-xyz: command not found

=== missing-binary-node | expect=non_product/missing_binary | status=- | source=verbatim ===
Error: spawn eslint ENOENT
    at ChildProcess._handle.onexit (node:internal/child_process:285:19)

=== missing-binary-go | expect=non_product/missing_binary | status=- | source=verbatim ===
cgo: exec gcc: exec: "gcc": executable file not found in $PATH

=== network-urllib-refused | expect=non_product/network | status=1 | source=captured ===
  File "/usr/lib/python3/request.py", line 1349, in do_open
    raise URLError(err)
urllib.error.URLError: <urlopen error [Errno 61] Connection refused>

=== network-npm-enotfound | expect=non_product/network | status=- | source=verbatim ===
npm ERR! code ENOTFOUND
npm ERR! errno ENOTFOUND
npm ERR! network request to https://registry.npmjs.org/left-pad failed, reason: getaddrinfo ENOTFOUND registry.npmjs.org

=== permission-open | expect=non_product/permission | status=1 | source=captured ===
Traceback (most recent call last):
  File "<string>", line 1, in <module>
PermissionError: [Errno 13] Permission denied: 'secret.txt'

=== port-in-use-python | expect=non_product/port_in_use | status=1 | source=captured ===
Traceback (most recent call last):
  File "<string>", line 1, in <module>
OSError: [Errno 48] Address already in use

=== port-in-use-node | expect=non_product/port_in_use | status=- | source=verbatim ===
Error: listen EADDRINUSE: address already in use :::3000
    at Server.setupListenHandle [as _listen2] (node:net:1740:16)

=== timeout-sleep | expect=non_product/timeout | status=124 | source=captured ===
(no output)

=== resource-enospc | expect=non_product/resource | status=- | source=verbatim ===
OSError: [Errno 28] No space left on device: '/home/user/proj/build/out.bin'

=== toolchain-engine | expect=non_product/toolchain | status=- | source=verbatim ===
error some-pkg@1.0.0: The engine "node" is incompatible with this module. Expected version ">=20". Got "18.0.0"

=== toolchain-docker | expect=non_product/toolchain | status=- | source=verbatim ===
Cannot connect to the Docker daemon at unix:///var/run/docker.sock. Is the docker daemon running?

=== toolchain-xcode | expect=non_product/toolchain | status=- | source=verbatim ===
xcode-select: error: tool 'xcodebuild' requires Xcode, but active developer directory '/Library/Developer/CommandLineTools' is a command line tools instance

=== toolchain-rate-limit | expect=non_product/toolchain | status=- | source=verbatim ===
gh: API rate limit exceeded for user ID 1. (HTTP 403)

=== toolchain-index-lock | expect=non_product/toolchain | status=128 | source=captured ===
fatal: Unable to create '/home/user/proj/repo/.git/index.lock': File exists.

Another git process seems to be running in this repository, or the lock file may be stale

=== flake-rerun | expect=non_product/flake | status=- | source=verbatim ===
tests/test_api.py::test_sync RERUN [100%]
tests/test_api.py::test_sync PASSED [100%]

=== product-pytest-assert | expect=product/code_defect | status=1 | source=captured ===
F                                                                        [100%]
=================================== FAILURES ===================================
____________________________________ test_a ____________________________________

    def test_a():
>       assert 1 + 1 == 3
E       assert (1 + 1) == 3

test_a.py:2: AssertionError
=========================== short test summary info ============================
FAILED test_a.py::test_a - assert (1 + 1) == 3
1 failed in 0.19s

=== product-syntax-error | expect=product/code_defect | status=1 | source=captured ===
  File "<string>", line 1
    def f(
          ^
SyntaxError: unexpected EOF while parsing

=== unknown-import-missing-module | expect=unknown/import | status=2 | source=captured ===

==================================== ERRORS ====================================
_________________________ ERROR collecting test_imp.py _________________________
ImportError while importing test module '/home/user/proj/p/test_imp.py'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
/Applications/Xcode.app/Contents/Developer/Library/Frameworks/Python3.framework/Versions/3.9/lib/python3.9/importlib/__init__.py:127: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
test_imp.py:1: in <module>
    from app.missing import thing
E   ModuleNotFoundError: No module named 'app'
=========================== short test summary info ============================
ERROR test_imp.py
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
1 error in 0.64s

=== product-tsc | expect=product/code_defect | status=- | source=verbatim ===
src/app.ts(12,5): error TS2345: Argument of type 'string' is not assignable to parameter of type 'number'.

=== product-rustc | expect=product/code_defect | status=- | source=verbatim ===
error[E0308]: mismatched types
 --> src/main.rs:4:18
  |
4 |     let x: i32 = "a";
  |            ---   ^^^ expected `i32`, found `&str`

=== product-go-build | expect=product/code_defect | status=- | source=verbatim ===
# example.com/app
./main.go:9:2: undefined: foo

=== product-mypy | expect=product/code_defect | status=- | source=verbatim ===
src/app.py:3: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]
Found 1 error in 1 file (checked 1 source file)

=== product-mixed-network-log | expect=product/code_defect | status=- | source=verbatim ===
WARNING urllib3: ECONNREFUSED while contacting metrics host, continuing
FAILED tests/test_calc.py::test_total - AssertionError: assert 4 == 5
E   assert 4 == 5

=== adversarial-permission-in-assert | expect=product/code_defect | status=- | source=verbatim ===
FAILED tests/test_acl.py::test_msg - AssertionError: assert 'Permission denied' == 'Access denied'
E   assert 'Permission denied' == 'Access denied'

=== adversarial-econnrefused-plus-assert | expect=product/code_defect | status=- | source=verbatim ===
ERROR retry: Connection refused, ECONNREFUSED 127.0.0.1:5432
E   AssertionError: expected 3 rows, got 2

=== unknown-cannot-find-module | expect=unknown/import | status=- | source=verbatim ===
Error: Cannot find module './x'
Require stack:
- /home/user/proj/index.js

=== unknown-make-error | expect=unknown/other | status=- | source=verbatim ===
make: *** [all] Error 2
