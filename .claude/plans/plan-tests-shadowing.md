# Plan: make plain `pytest` import claudekit's own `tests` package, not a foreign one from site-packages

Status: draft (2026-12-21), written by the planner; ready for /review.
Next step: step 1 (heading `### Step 1`: write the failing tests first). Steps 1-5 are in order; there
is no conditional step.
Tier: 2 (test infrastructure only: one conftest edit, one new helper module, one new test file, one
changelog file; no `src/`, no hook, no security code, no CI file). Follow-up to
`plan-suite-speedup.md` L92-104, which deferred this ("A follow-up plan is warranted").
Author context: read-only exploration; NO shell tool was available in this spawn, so nothing below was
executed. Every claim about Python's import order is from the language rules (PEP 420) and is marked
UNVERIFIED until step 3 runs it, EXCEPT what the coordinator verified after drafting: on
`/Library/Frameworks/Python.framework/Versions/3.12`, `bin/pytest` exists and `import tests` resolves
to `site-packages/tests/__init__.py` (a regular package), so the foreign shadow is real. File:line
facts were grepped in this spawn.

Files:
- tests/_tests_pin.py
- tests/conftest.py
- tests/test_tests_package_pin.py
- changelog.d/tests-shadowing.md

(`tests/_tests_pin.py`, `tests/test_tests_package_pin.py` and `changelog.d/tests-shadowing.md` are new.
Nothing else is written. No existing test file is edited; the 68 files that import
`tests.queue_flow.helpers...` stay untouched.)

## Agreed rules checked

`ck decide match "tests package shadowing conftest"` was run by the coordinator: no matching rules
(verified). Rules known from the owner's global instructions:
- G-040 (clean start: file-size limits, no module-level mutable state): touched. The helper is one
  ~25-line function, no module-level mutable state, files far under 300 / 200 lines. Plan complies.
- G-036 (independent work in parallel): not touched.
- No other rule id applies. Prior searches (`review-record.py rejections search`,
  `knowledge-ledger.py search` with "tests package shadow site-packages pytest") were NOT run
  (no shell in this spawn): UNVERIFIED, treat as unknown, not as "no prior".

## Phase 0 precheck

Ownership/data model: the repo's `tests/` is a directory WITHOUT `__init__.py` (the only
`__init__.py` references under `tests/` are text inside 8 test files and one fixture doc, e.g. `test_packaging.py:41,44`, which
assert on `src/`; a filename grep found no `tests/__init__.py`, and the speedup plan read it as absent). pytest's default `prepend` import mode therefore puts
each test file's own directory on `sys.path` (that is how `tests/conftest.py:108`,
`from _worktree_fixtures import wt_env`, resolves), and `from tests.queue_flow.helpers.fakes import ...`
(ESTIMATE from a grep count: about 68 files, 104 lines, e.g. `tests/queue_flow/helpers/bisect_rig.py:11`, `tests/queue_flow/test_workid.py:9`)
resolves only because `python -m pytest` with cwd = repo root puts the root on `sys.path` and `tests`
then imports as a PEP 420 namespace package. Per PEP 420 a REGULAR package named `tests` found on ANY
`sys.path` entry (for example `site-packages/tests/__init__.py` from a badly packaged wheel) wins over a
namespace directory, even one earlier on the path. That is the shadowing, and it is why plain `pytest`
(cwd not on `sys.path`) fails while `python -m pytest` happens to work. The value of the fix sits in
exactly two places: how `tests` is bound in `sys.modules` before collection (`tests/conftest.py`, which
already does the same kind of rebinding for `claudekit` at lines 38-45) and a test that proves it. No
other file carries value. Model and files agree; proceed.

## Options weighed (evidence from the code)

| Option | Verdict | Evidence |
|---|---|---|
| A. add `tests/__init__.py` | rejected | pytest then names every top-level test `tests.<name>` and inserts the repo root, not `tests/`, on `sys.path`: `conftest.py:108` and every `from _worktree_fixtures import ...` breaks (at least `conftest.py:108`, `tests/_git_state_fixtures.py:15`, `tests/test_git_state_rebase.py:16`, `tests/test_worktree_archive.py:21`, `test_worktree_concurrency.py:17`, `test_worktree_containment.py:18`, `test_worktree_manager.py:30`, `test_worktree_reap.py:19`; the grep was cut at 15 hits). `tests/queue_flow/` has no `__init__.py` either, so naming would become mixed. Touches ~450 module names. This is the change `plan-suite-speedup.md:100-102` refused. |
| B. `pythonpath = .` / rootdir / ini | rejected | Adds the root to `sys.path` only. A foreign REGULAR package still beats our namespace directory wherever the root sits (PEP 420, UNVERIFIED by run). It also needs a new `[tool.pytest.ini_options]` in `pyproject.toml`, which has none today (`pyproject.toml` sections end at `[tool.mypy]`, no pytest section) and which `plan-suite-speedup.md` Files also edits: a merge conflict and a change to rootdir discovery for no gain. |
| C. `--import-mode=importlib` | rejected | Stops pytest putting `tests/` on `sys.path`, so the `_worktree_fixtures` imports break, and it does not put the root on the path either. |
| D. rename the import root (`from tests.queue_flow.helpers` -> something else) | rejected | about 68 files, 104 lines (ESTIMATE); a new generic top-level name (`helpers`, `queue_flow`) would be exposed to the same collision class. |
| E. guard only (fail loudly) | rejected alone | Diagnoses but leaves plain `pytest` red. Kept as a part of the chosen fix. |
| F. pin `sys.modules["tests"]` to our directory in conftest, with a proof test | CHOSEN | Needs no `tests/__init__.py`, no `sys.path` change, no ini file, no edit to the 68 importers; it is the in-repo version of the shim the operator uses today (a dir whose `tests/__init__.py` appends `<worktree>/tests` to `__path__`). Same pattern as `conftest.py:38-45`. |

The stop condition (every fix needs `tests/__init__.py` plus a conftest rewrite over 50 files) does not
hold: option F touches one conftest.

## Scope

In: `tests` resolves to `<worktree>/tests` under plain `pytest`, `python -m pytest`, and xdist workers,
even with a foreign regular `tests` package on `PYTHONPATH`.
Out: the foreign package itself (not ours to remove); `tests/__init__.py`; `pyproject.toml`; CI files;
retiring the operator's shim directory (it lives outside the repo; after merge it is simply no longer
needed, and it is harmless if kept because it is replaced by the pin).

## Prerequisites

- `python3` 3.12 with pytest (the suite already needs it). The repo targets py3.9 (`mypy` py3.9 target,
  CLAUDE.md): the helper uses only `importlib`, `types`, `pathlib`, `sys`.
- No full suite: owner rule and a full run is in progress on this machine. All validation below is narrow.

## Implementation Steps

### Step 1 - tests first (red)

File: `tests/test_tests_package_pin.py` (new, under 200 lines).
Action: create. Imports `pin_tests_package` from `_tests_pin` (same import style as `_worktree_fixtures`;
fails to import until step 2, which is the red).
Details:
- `TESTS = Path(__file__).resolve().parent`; a fixture `restore_tests_modules` that snapshots the FULL
  set of `sys.modules` entries whose key is `tests` or starts with `tests.`, plus the parent-package
  attributes (each `tests.<child>` attribute on the parent module objects), and on teardown restores
  that exact set (removing extras, re-setting the attributes) and calls `importlib.invalidate_caches()`.
  Needed because the pin deletes `tests.*` entries and class identity such as `FixedClock` must not
  change for tests that run later in the same process.
- `test_tests_package_is_ours`: `[Path(p).resolve() for p in sys.modules["tests"].__path__] == [TESTS]`
  and `importlib.import_module("tests.queue_flow.helpers.fakes").__file__` is under `TESTS`.
- `test_pin_replaces_a_foreign_module` (uses the fixture): put a `types.ModuleType("tests")` with
  `__path__ = [str(tmp_path)]` into `sys.modules` plus a fake `tests.stale` entry; call
  `pin_tests_package()`; assert `__path__` resolves to `[TESTS]` and `tests.stale` is gone.
- `test_pin_keeps_a_good_module_and_its_submodules` (uses the fixture): import
  `tests.queue_flow.helpers.fakes`; set a sentinel attribute on `sys.modules["tests"]` and another on
  the submodule; record `id`/identity of `sys.modules["tests"]`; call the pin twice; assert both
  sentinels survive and `sys.modules["tests"]` is the identical object (no needless eviction).
- `test_foreign_package_really_shadows_a_namespace_tests` (control, makes the next test non-vacuous):
  write `tmp_path/foreign/tests/__init__.py` (`MARK = "foreign"`), run
  `sys.executable -c "import tests; print(tests.__file__)"` with `cwd=` repo root and
  `PYTHONPATH=tmp_path/foreign`; assert the printed path is under `foreign`. If this assertion fails the
  premise is wrong and the whole plan must be revisited: it is an `assert`, never a `skip`.
- `test_plain_pytest_resolves_our_tests_with_a_foreign_package_present`: child process
  `[sys.executable, "-m", "pytest", "--rootdir", str(ROOT), "-p", "no:cacheprovider", "-q",
  str(ROOT/"tests/queue_flow/test_workid.py")]` with `cwd=tmp_path/"cwd"` (an empty dir, so cwd is not
  the repo root: this is the plain-`pytest` condition), env = copy of `os.environ` minus
  `PYTEST_ADDOPTS` and every `PYTEST_XDIST_*` / `PYTEST_CURRENT_TEST`, plus
  `PYTHONPATH=tmp_path/foreign`; `timeout=120`. Assert return code 0 and `passed` in stdout.
  `test_workid.py:9` does `from tests.queue_flow.helpers.fakes import NOW`; the foreign package has no
  `queue_flow`, so a shadowed run fails at import with ModuleNotFoundError.
Done-when: before step 2 the file errors on import of `_tests_pin` (red, expected). Do not weaken any
assertion to get green later.

### Step 2 - the helper

File: `tests/_tests_pin.py` (new, about 30 lines, no module-level mutable state).
Action: create `pin_tests_package()`:
```python
def pin_tests_package() -> None:
    here = Path(__file__).resolve().parent
    current = sys.modules.get("tests")
    if current is not None:
        if [Path(p).resolve() for p in getattr(current, "__path__", [])] == [here]:
            return
    for name in [m for m in sys.modules if m == "tests" or m.startswith("tests.")]:
        del sys.modules[name]
    pkg = types.ModuleType("tests")
    pkg.__path__ = [str(here)]
    pkg.__package__ = "tests"
    sys.modules["tests"] = pkg
    importlib.invalidate_caches()
```
Details: the early return keeps the normal `python -m pytest` case untouched (our namespace path is
exactly `[here]`). A foreign regular package, or a namespace package merged with a foreign directory
(two `__path__` entries), gets replaced. It does not touch `sys.path`: nothing is inserted at index 0,
so no repo-root directory (`scripts`, `docs`, ...) can shadow an installed module. After it, the import
system finds `tests.queue_flow...` through the new module's `__path__`; `queue_flow` and `helpers` stay
namespace sub-packages as today. Docstring states the reason (PEP 420: a regular `tests` anywhere on
`sys.path` beats our namespace directory) and the one cost (a plugin that imported a foreign `tests`
earlier loses that entry from `sys.modules`; none is known). Imports: `importlib`, `sys`, `types`,
`pathlib.Path` only.
Done-when: `python3 -m pytest tests/test_tests_package_pin.py -q -p no:cacheprovider` collects without
import errors; the in-process tests pass; the child test may still fail until step 3.

### Step 3 - call it from conftest

File: `tests/conftest.py`.
Action: edit. Next to the existing late import at line 108 (`from _worktree_fixtures import wt_env  #
noqa: E402,F401`) add `from _tests_pin import pin_tests_package  # noqa: E402`, and as the FIRST
statement inside `pytest_configure` (def at line 34, before the marker registration at 35-37) add
`pin_tests_package()`. `pytest_configure` runs before collection and on every xdist worker, so it precedes every
`from tests...` import in a test module. Ordering assumption, stated explicitly: `tests/conftest.py` is
an INITIAL conftest because the argument path is under `tests/` (verified by the coordinator via grep:
neither `tests/conftest.py` nor `tests/_worktree_fixtures.py` has a top-level `from tests` or
`import tests`, so loading them does not bind `tests` early). Not protected: a plugin loaded with
`-p` or `--pyargs` that imports `tests.*` before `pytest_configure`; out of scope, named in Risk.
Add a one-line comment pointing to `_tests_pin.py`. Nothing else in the file changes; `conftest.py`
stays about 112 lines.
Done-when: `python3 -m pytest tests/test_tests_package_pin.py -q -p no:cacheprovider` is green,
including the control and the child test. Then mutation check: comment out the `pin_tests_package()`
call, rerun; `test_plain_pytest_resolves_our_tests_with_a_foreign_package_present` must FAIL, and its
captured child output must contain `ModuleNotFoundError` (any other failure text, e.g. a timeout or an
unrelated import error, does NOT count: reject it and investigate). The child-process test carries the
proof; `test_tests_package_is_ours` is NOT claimed to fail under mutation (under `python -m pytest` the
namespace `tests` is already ours). Restore the call and rerun to green. Remove `__pycache__` for `tests/` after the mutation
(stale bytecode, see the owner memory on same-size mutations).

### Step 4 - real-world and neighbour checks (narrow, no full suite)

File: none written.
Action: from the worktree root run, each as its own command, rc taken before any pipe:
1. the Python 3.12 install where the shadow was observed (verified: `import tests` there resolves to
   `site-packages/tests/__init__.py`), with the real plain `pytest` script from that install, located as
   `dirname(<that python>.sys.executable)/pytest`
   (`/Library/Frameworks/Python.framework/Versions/3.12/bin/pytest` exists, verified); the step fails
   loudly if the script is missing, never falls back to `python -m pytest`:
   `pytest tests/queue_flow -q -p no:cacheprovider` with NO shim directory on `PYTHONPATH`.
2. same install: `pytest tests/test_worktree_reap.py tests/test_git_state_rebase.py -q` (proves the
   `_worktree_fixtures` path is intact).
3. xdist: `python3 -m pytest tests/queue_flow -q -n 2 -p no:cacheprovider` (workers run
   `pytest_configure` too).
4. `python3 -m pytest tests/test_ci_parallel_suite.py tests/test_hook_behavioral_coverage.py -q`:
   both scan `tests/**/test_*.py` (`test_ci_parallel_suite.py:153`, `test_hook_behavioral_coverage.py:44`);
   the new file must not change them. The new test file must not name a registered hook script.
Done-when: all four exit 0 and show a non-zero `passed` count. Result recorded in the PR body.

### Step 5 - lint, types, changelog

Files: `changelog.d/tests-shadowing.md` (new); the three test files above (checked).
Action: create the changelog file in the format of `changelog.d/README.md` (title line `### ` then one
`- Fixed: ...` bullet: plain `pytest` no longer fails when another installed package ships a top-level
`tests`; maintainers only). Whether CI requires a changelog file for a test-only change is UNVERIFIED;
it is added for safety. Run `ruff check tests/conftest.py tests/_tests_pin.py
tests/test_tests_package_pin.py`, `mypy`, `python3 scripts/build-changelog.py --check`.
Done-when: the three commands exit 0.

## Testing Strategy

The proof is the pair in `tests/test_tests_package_pin.py`: a control that shows a foreign regular
`tests` really beats a namespace `tests`, and a child plain-`pytest` run (cwd off the repo root, foreign
package on `PYTHONPATH`, no shim) that must pass because of the pin and that fails when the pin call is
removed (step 3 mutation). In-process tests cover replace / keep / idempotence. Behavioural coverage of
the 68 importers comes for free: step 4 runs `tests/queue_flow` under plain `pytest` and xdist.

## Validation commands

```
python3 -m pytest tests/test_tests_package_pin.py -q -p no:cacheprovider
ruff check tests/conftest.py tests/_tests_pin.py tests/test_tests_package_pin.py
mypy
python3 scripts/build-changelog.py --check
```
Plus step 4. Not run: the full suite (owner rule; `python3 -m pytest tests/` belongs to the merge gate).

## Rollback Plan

Revert the one commit. Effect: `tests/conftest.py` loses two lines, the two new test/helper files and the
changelog file go away; behaviour returns to today's (works with `python -m pytest` from the repo root,
needs the operator's shim for plain `pytest`). No data, schema or installed-tree change. If the pin
misbehaves in one place only (some plugin), delete the single call in `pytest_configure` and keep the
tests marked `xfail` with a reason pointing here.

## Risk Assessment

- PEP 420 precedence is now confirmed on the real install (coordinator check, see Author context). The
  child-process behaviour of the pin itself was reasoned, not run (no shell in this spawn): UNVERIFIED
  until step 3. Step 3's control test measures the premise; if it fails, stop and re-plan.
- A plugin loaded via `-p` / `--pyargs` that imports `tests.*` before `pytest_configure` is not
  protected by the pin (none is known in this repo).
- The helper uses one implementation only (`types.ModuleType`, stdlib, valid on py3.9).
- A module that was imported as `tests.X` before the pin and kept elsewhere would be a different object
  from a later import: only when the pin replaces a foreign package, never in the normal path (early
  return). The unit-test fixture restores exact snapshots for that reason.
- Double import already exists: `tests/queue_flow/test_register_roundtrip.py:6` imports
  `tests.queue_flow.test_register_hooks`, which pytest also loads as `test_register_hooks`. Unchanged.
- Blast radius: `tests/conftest.py` is loaded by every test; the change is two lines and a no-op when
  `tests` already resolves correctly. No GOD-NODE graph check was possible (no shell).
- Nested pytest in the new test costs about 2-5 s and writes nothing into the repo
  (`-p no:cacheprovider`, `--rootdir` set, `tmp_path` cwd).

## Code Quality

One small helper in its own module, no module-level mutable state, no `sys.path` mutation, docstring
states why. Test file well under 200 lines, one fixture. No new dependency (stdlib only). Style per
`ruff` (100) and bash/py3.9 rules in CLAUDE.md.

HANDOFF TO: reviewer
Plan: `.claude/plans/plan-tests-shadowing.md`. Tier 2, Files: 4 (3 new, 1 edited). Review focus: (1) is
the pin's early-return comparison right for `python -m pytest` and for a namespace package merged with a
foreign directory; (2) does the child test really exercise plain `pytest` (cwd not root); (3) are
options A-E fairly dismissed.
