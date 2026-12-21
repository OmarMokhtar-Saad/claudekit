# Plan: queue docs readers mode (runner side, opt-in)

Tier: 3 (merge-gate behaviour, fail-closed safety surface; one config key, no schema/oracle change)

## Problem
A batch whose members only touch docs still runs the whole suite on the Pro (~15,800 tests, 25 min
loaded). Add an opt-in "readers mode" (owner choice over a pure skip): when every file changed
between the batch's merge-base with trunk and the batch sha matches the vetted doc globs, the
worker runs ONLY the test files that read those docs (same pass recipe, `build_passes`), and
`result.json` records that it was a docs-readers run, the changed files and the reader files.
Anything else, any git error, a non-doc rename/delete, a missing reader file -> the full suite
(fail closed). Default off = today's behaviour exactly.

## Decision: runner, not dispatcher
The worker (`Worker._execute`, `runner_work.py`) runs on the Pro in the batch worktree, owns the
lock, the log and `result.json`, and already has the sha. The dispatcher has no checkout and would
need an ssh round trip plus a job-file field; dispatch.py, batch.py, dispatch_config.py are being
changed in another worktree (PR #233) and stay untouched.

## Oracle check (no count baseline)
The oracle and dispatcher read only `exit`, `failed_tests`, `duration_s`, `timed_out`, `cancelled`,
`lost` (oracle_types.classify, oracle_hold, dispatch_reconcile, bisect). A grep of
`src/claudekit/queue/*.py` finds no collected-test-count baseline or "tests dropped" comparison;
the only count logic is `runner_passes.final_exit`, per run: a pass that claims success with zero
tests is a fault, and one pass with no tests is fine when its partner ran tests. A smaller count
from the reader list is therefore internally consistent (both passes count the same reader files)
and extra result keys are ignored. A readers run is green evidence only for the docs-reading tests;
that is the intended trade-off the owner chose.

## Vetted constants (in code, not config)
`src/claudekit/queue/runner_docs_readers.py`:
- `VETTED_GLOBS = (".claude/plans/**", "docs/**")`.
- `READER_TESTS`: every test file that reads those trees. Derived two ways and unioned: an audit
  hook (`sys.addaudithook` on open/listdir/scandir plus subprocess argv) over the whole `tests/`
  tree on 2026-12-21, and a generous static scan (literals `docs`, `plans`, `.claude/plans`,
  `plan-*.md`, `rglob("*.md")`, `os.walk`, `git ls-files`, `git grep`). The audit decides the
  list; the static scan only feeds the guard. Result: 28 entries, 829 of 15,894 tests (5.2%); the full list ran green in 8 minutes at -n 4
  under load, the install tests dominating.
  `tests/test_fileguard_allowlist.py` (3,755 tests, only two read docs/HOOKS.md) is listed by
  pytest node id, so entries are files or `file::test` ids; the worktree check strips `::`. Readers that need a plan or doc the batch itself changed are covered because the
  worktree holds the batch tree.
Config can only opt in: `docs_only_readers` (bool, default false) and `docs_only_trunk` (default
`main`, validated like `remote`). A config naming other globs fails (`ConfigError`: unknown key).

## Design
- `runner_docs.py`: `glob_regex`, `parse_diff`, `DocsOnly.decide(worktree, sha)`: fetch the trunk
  into a private ref `refs/ck-queue/docs-base`, `merge-base`, `git diff --name-status -z
  --no-renames`; statuses A/M/D only (a renamed non-doc becomes D + A of non-docs, so it fails
  the match); no `..`, no absolute paths; at most 200 files; any non-zero exit, timeout, bad sha,
  empty diff, exception -> None. `reader_targets(worktree)` returns the list only when every reader
  file exists in the worktree, else None.
- `runner_work.py`: `WorkDeps.exec` (None = never), `Worker._docs_readers` for `start` jobs only;
  `_argvs(job, readers)` swaps the targets; `Outcome.changed/readers`; result keys
  `docs_readers_run`, `changed_count`, `changed_files` (first 50), `reader_files`. `failing` kind
  and `lost`/`cancel`/`timeout` handling are unchanged.
- CLI `run_work` passes `exec=real_exec`.

## Files:
- src/claudekit/queue/runner_docs_readers.py (new: VETTED_GLOBS, READER_TESTS)
- src/claudekit/queue/runner_docs.py (new: matcher, diff decision, reader_targets; under 300 lines)
- src/claudekit/queue/runner_config.py (edit: two keys, two fields)
- src/claudekit/queue/runner_work.py (edit: dep, outcome fields, readers branch, result keys)
- src/claudekit/cli/queue/runner.py (edit: pass `exec=real_exec`)
- docs/queue-flow/INSTALL.md (edit: new section)
- tests/queue_flow/test_docs_readers_match.py (new: matcher, config, parser)
- tests/queue_flow/test_docs_readers_run.py (new: worker behaviour with scripted git)
- tests/queue_flow/test_docs_readers_guard.py (new: reader-list guard)
- tests/queue_flow/helpers/docs_rig.py (new: scripted git rig)
- tests/queue_flow/helpers/docs_readers_exempt.py (new: audited non-readers with reason)
- tests/queue_flow/helpers/runner_fakes.py (edit: `work_deps(git=False)` passes `exec`)

## Steps
1. Config keys; tests for default, bad values, unknown glob key.
2. `runner_docs_readers.py` + `runner_docs.py`; matcher and decision tests with scripted git.
3. Worker wiring and result keys; CLI passes `real_exec`.
4. Guard test and the exempt table; INSTALL.md section.
5. Targeted pytest, run the reader list once, ruff, plan index check, two mutations.

## Tests
- off (default): no git call from the mode, full `tests/` argv, no new result keys.
- all docs (A/M/D under both globs): argv is exactly the reader files, one run, marker and file
  lists present, exit 0; with `suite_workers` > 0 both passes use the reader list.
- one non-doc file, a non-doc delete, a new test file, README, `T` status, `..` path, empty diff,
  201 files -> full suite, no marker. Git failure at fetch, merge-base, diff -> full suite.
  A reader missing from the worktree -> full suite. `failing` kind never reads the diff.
- Guard `test_docs_readers_guard.py`: scans every `tests/**/*.py` and `conftest.py` for the broad
  patterns above (plus tests that import a matching helper module); each match must be in
  `READER_TESTS` or in the audited `EXEMPT` table (tests/queue_flow/helpers/docs_readers_exempt.py,
  about 130 files in six reason groups, each confirmed by the audit showing no real read);
  vacuity checks: every listed reader/exempt file exists, no overlap, listed readers are at most
  15% of the test files.
- Indirect readers (a test that runs a script or the installer in a subprocess, which the audit
  hook cannot see): the guard also sweeps `scripts/`, `.claude/operations/scripts/`, `src/` (queue
  code excluded) and `install.sh` for programs that name the vetted trees, then requires every
  test that names such a program to be in `READER_TESTS` or `EXEMPT`. This found
  `test_request_shaping.py`, which runs gen-docs and gen-plan-index on the real tree; it is a
  reader. Installer-driven tests are exempt with a reason: `install_overrides.py` names
  `plans/archive/README.md` only to skip it as runtime state.
- Mutations, each must fail a test: matcher accepts any path; one reader dropped from
  `READER_TESTS` (guard fails); status filter accepts `T`. The rename (non-doc rename becomes D+A
  of non-docs) and `failing`-kind behaviours stay covered by `test_docs_readers_match.py` and
  `test_docs_readers_run.py`; they are not part of the mutation set.
Run: `/Users/omarmokhtar/.local/ck-queue/venv/bin/python -m pytest -q -p no:cacheprovider
tests/queue_flow`, plus the reader list once and `python3 scripts/gen-plan-index.py --check`.
No full suite.

## Amendment: slow installer tests moved to EXEMPT
`test_install.py`, `test_install_hook_count.py`, `test_install_receipts.py` and
`test_hook_delivery.py` (up to 97 s each) left `READER_TESTS`. They only read plans/docs by copying
the kit tree to a tmp dir; install.sh and gen-docs count_hooks never read plans or docs content
(install.sh copies named subdirs; plans are never installed). Proof: with `plans/archive` deleted
and moved, `docs/cli.md` edited and new files added under `.claude/plans` and `docs/`, the four
files gave 77 passed. A docs-only PR cannot change their outcome. Fail-safe: if install.sh ever
starts reading plans or docs, move them back.

## Security
Globs and readers are constants in code; git argv is a list with validated shas and a
config-validated trunk/remote; paths from git are matched, never executed; every error path widens
to the full suite, never to a smaller run. The trunk fetch writes only a private ref.

## Residual risk (reported to the owner)
The exempt table is an audit snapshot: a currently tmp-only test that later starts reading the real
docs is caught only if it also changes the scanned patterns. Python-subprocess readers are covered by the
indirect sweep above; a reader that reaches the docs through a program the sweep does not name
would not be seen. The mode is default off; the owner enables it.

## Rollback
Remove `docs_only_readers` from the runner config (or revert the commit). New keys are optional.

## Agreed rules checked
G-040 (source files < 300 lines, test files < 200, helpers split by job, no module-level mutable
state: constants are tuples, `Exec` injected). G-036 (parallel with the dispatcher-batch work in
another worktree, disjoint files). G-046 (no push in this task). G-034/G-041 do not apply.
