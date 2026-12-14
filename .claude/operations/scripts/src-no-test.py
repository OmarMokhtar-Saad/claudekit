#!/usr/bin/env python3
"""src-no-test.py - advisory: pushed commits change source code but no test file.

  src-no-test.py [--range A..B]
      Print one ADVISORY line when the range changes code-suffix source files and no test file.
      Without --range: merge-base with origin/main (else main), else @{u}..HEAD, else silent.
      Exit 0 always (advisory, fails open; a failure prints one `src-no-test: skipped` stderr line).

Classifier constants follow the ChaosEngine quality-gate test detector; `__tests__` is added
deliberately for Jest layouts. Reuses read_range/_match/DOCS from review-risk.py. stdlib, py3.9.
"""
import argparse
import importlib.util
import subprocess
import sys
from pathlib import Path

EXCLUDE_DIRS = frozenset({"vendor", "node_modules"})
DIR_MARKERS = frozenset({"tests", "test", "e2e", "__tests__"})
CODE_SUFFIXES = (".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".java", ".kt", ".go",
                 ".rs", ".cs", ".rb")
JS_TEST_SUFFIXES = (".spec.ts", ".spec.tsx", ".spec.js", ".spec.jsx", ".spec.mjs", ".spec.cjs",
                    ".test.ts", ".test.tsx", ".test.js", ".test.jsx", ".test.mjs", ".test.cjs")
HELPER_DIRS = frozenset({"helpers", "helper", "fixtures", "pages", "page_objects", "page-objects",
                         "pageobjects", "utils", "support"})
EXCLUDED_BASENAMES = frozenset({"conftest.py", "__init__.py", "helpers.py", "helper.py"})
HELPER_SUFFIXES = ("page.ts", "page.js", "page.py", "helper.py", "helpers.py")
JAVA_TEST_ENDINGS = ("Test.java", "Tests.java", "IT.java", "Steps.java", "Test.kt")


def _parts(path):
    norm = str(path).replace("\\", "/")
    return [p for p in norm.split("/") if p and p != "."]


def _named_test_file(name):
    lower = name.casefold()
    if lower.startswith("test_") and lower.endswith(".py"):
        return True
    if lower.endswith("_test.py") or lower.endswith("_test.go") or lower.endswith("_spec.rb"):
        return True
    if name.endswith(JAVA_TEST_ENDINGS) or name.endswith("Tests.cs"):
        return True
    return lower.endswith(JS_TEST_SUFFIXES)


def is_test_path(path):
    parts = [p.casefold() for p in _parts(path)]
    if not parts or any(p in EXCLUDE_DIRS for p in parts):
        return False
    name = parts[-1]
    if not name.endswith(CODE_SUFFIXES):
        return False
    if _named_test_file(_parts(path)[-1]):
        return True
    if any(p in HELPER_DIRS for p in parts[:-1]):
        return False
    if name in EXCLUDED_BASENAMES or name.endswith(HELPER_SUFFIXES):
        return False
    return any(p in DIR_MARKERS for p in parts[:-1])


def is_source_path(path, rv):
    parts = [p.casefold() for p in _parts(path)]
    if not parts or not parts[-1].endswith(CODE_SUFFIXES):
        return False
    if any(p in EXCLUDE_DIRS for p in parts) or is_test_path(path):
        return False
    if any(p in DIR_MARKERS for p in parts[:-1]) or parts[-1] == "conftest.py":
        return False
    return not rv._match(str(path).replace("\\", "/"), rv.DOCS)


def advise(files, rv):
    paths = [p for p, deleted in files if not deleted]
    source = sorted(p for p in paths if is_source_path(p, rv))
    if not source or any(is_test_path(p) for p in paths):
        return None
    shown = ", ".join(source[:3])
    if len(source) > 3:
        shown += ", +%d more" % (len(source) - 3)
    return ("ADVISORY src-without-test: %d source file(s) changed, no test file changed (%s). "
            "Add or update a test, or ignore if the change is behavior-neutral."
            % (len(source), shown))


def load_review_risk():
    try:
        path = Path(__file__).with_name("review-risk.py")
        spec = importlib.util.spec_from_file_location("review_risk", path)
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception:
        return None


def _git_ok(*args):
    proc = subprocess.run(("git",) + args, capture_output=True, text=True)
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def default_range():
    """Return (range or None, skip reason or None)."""
    for ref in ("origin/main", "main"):
        if _git_ok("rev-parse", "--verify", "--quiet", ref + "^{commit}")[0] == 0:
            code, base, err = _git_ok("merge-base", ref, "HEAD")
            if code != 0 or not base:
                return None, "merge-base failed: " + err[:120]
            return base + "..HEAD", None
    if _git_ok("rev-parse", "--verify", "--quiet", "@{u}")[0] == 0:
        return "@{u}..HEAD", None
    return None, None


def run(argv):
    parser = argparse.ArgumentParser(prog="src-no-test.py")
    parser.add_argument("--range", dest="rng", default=None)
    args = parser.parse_args(argv)
    rv = load_review_risk()
    if rv is None:
        print("src-no-test: skipped (review-risk.py unavailable)", file=sys.stderr)
        return
    rng, reason = (args.rng, None) if args.rng else default_range()
    if reason:
        print("src-no-test: skipped (%s)" % reason, file=sys.stderr)
        return
    if rng is None:
        return
    files, _added = rv.read_range(rng)
    line = advise(files, rv)
    if line:
        print(line)


def main(argv=None):
    try:
        run(sys.argv[1:] if argv is None else argv)
    except SystemExit:
        pass
    except Exception as exc:
        print("src-no-test: skipped (%s)" % str(exc)[:120], file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
