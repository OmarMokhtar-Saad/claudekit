# Plan: Q5 source-without-test advisory (audit row B6)

Status: ready for review (round 2 revision of the round-1 REVISE; every finding resolved below)
Tier: 2. Chosen and final. Why: CLAUDE.md defines Tier 3 as security, migrations or more than 15 files; this change has 10 files and no security/schema surface, and the hook edit is one advisory function that cannot change an exit code. `.claude/hooks/*` sits in review-risk.py:34 `SENSITIVE`, but that list only widens the /code-review lens budget (review-risk.py:103-118 region); it is not a tier rule. The `Files:` list below is complete either way, so a reviewer who prefers Tier 3 handling loses nothing.
Files: .claude/operations/scripts/src-no-test.py, .claude/hooks/pre-push.sh, .claude/hooks/README.md, tests/src_no_test_helpers.py, tests/test_src_no_test.py, tests/test_src_no_test_range.py, tests/test_src_no_test_hook.py, tests/test_src_no_test_mutants.py, changelog.d/ce-src-no-test.md, .claude/plans/plan-ce-src-no-test.md

Verdict: BUILD (thin). Not a SKIP: nothing prints this advisory today. Near-miss for the SKIP clause: `review-risk.py:103-107` already computes a `no-tests` signal, but it only raises the /code-review budget and is shown only when the owner runs /code-review.

## Agreed rules checked
`ck decide match` (run by the coordinator): no project rules; G-040 (clean start: lint + size limits + no module state + shared test setup in a helpers file, one helper for repeated checks) applies and is honored: ruff in Step 6, source <=300 lines, every test file <=200 lines, `tests/src_no_test_helpers.py` holds shared setup (same pattern as `tests/ceiling_raise_helpers.py`, imported at tests/test_ceiling_raise.py:6), no module-level mutable state. G-034 (games), G-041 (Allure), G-027, G-017, G-019: not touched.

## Prior rejections addressed
Searches were run by the coordinator, not by this planner (no Bash): `review-record.py rejections search "src no test advisory pre-push"` returned 17 hits, matching only on the word "test" (agent-memory-learning, e2e-lane-a, e2e-pipeline-test-task); `knowledge-ledger.py search` returned two reflections. A hit is a prior, not proof; a miss is unknown. Raw output: /private/tmp/claude-501/s/573858569889/scratchpad/q5-rejections.txt and q5-ledger.txt.

| Recurring cause (rejections + ledger) | Validated match? | What this plan does differently |
|---|---|---|
| Mutation-proof overclaim: claiming mutants were run when they were not | Yes (pattern recurs across the 17 hits) | Mutants are real pytest tests (`tests/test_src_no_test_mutants.py`) that write a mutated copy of the script, run it, and assert it produces the wrong output. The commit message may only quote that pytest result; no "I ran a mutant by hand" claim exists anywhere. Anchors are `count == 1` asserted so a drifted anchor fails loudly instead of silently mutating nothing. |
| Contradictory counts and numbers | Yes | One count only: 10 files in `Files:` (script, hook, README, helpers, 4 test files, fragment, plan). Test counts are not stated; line limits are. |
| Coverage claimed by tests that do not exercise the branch | Yes | Every silent assertion has a positive control (same fixture shape, src-only commit, must print the advisory), so a crash or an import failure cannot pass as "silence". Each fallback branch (origin/main, main, @{u}, none) has its own fixture. |
| ledger reflection-69ea5048d47c: tests written from remembered APIs | Yes | `read_range(rng)` was read this round at review-risk.py:56-66: it raises `InputError` on an empty range or one starting with `-` (L57-58), runs `git diff --name-status <rng> --` and returns `(files, added)` where `files` is a list of `(path, deleted_bool)` tuples (path = last tab field, so a rename yields the new path; `deleted_bool` = status letter `D`, L63) and `added` is the list of `+` lines. Fixtures and `advise()` are written against that shape. |
| ledger reflection-f25d917a5b0b: hook failures dismissed as noise | Yes | Fail open stays (exit 0 always), but a failure is no longer silent: import failure or a git error prints one `src-no-test: skipped (<reason>)` line to stderr, and pre-push.sh does not discard stderr (dispatch.sh:336-344 routes advisory stderr into the notes). A normal "nothing to say" (empty range, no base ref) prints nothing. |

## Phase 0: design precheck and evidence
Model: advisory derived from one git diff range; never blocks (exit 0 always); fails open with a visible stderr note. The value sits in two files: a new classifier script, and the hook that already owns the push surface (`pre-push.sh`, registered `advisory` at dispatch-registry.json:75 with `command_matcher` `^\s*git\s+push`). That row needs no edit: no UNWIRED entry, no registry change. The model covers the files that carry the value.

Gap re-check on this worktree (cut from origin/main):
- No hook compares changed src against changed tests: grep for "no test|without test|test file" in `.claude/hooks/*.{sh,py}` only hits post-implement.sh:114 and pre-push.sh:132 (both "no test_cmd configured"). pre-push.sh `main()` (L233-278) runs check_branch (L243), check_uncommitted (L246), run_tests (L249), run_lint (L255), run_build (L261) only.
- `test-protect-gate.py` has no `git diff` use; it guards edits to existing tests. `check-comment-replacement.sh:72,90` diffs staged files for comment regexes only. `test_depth_by_tier` (plan-ce-p11-test-depth.md) is a prompt-text rule.
- Reusable reader: `review-risk.py` `read_range()` L56-66, `_match()` L45-46, `DOCS` L37 (`*.md`, `docs/*`, `.ai/*`, `.claude/plans/*`); `if __name__ == "__main__"` guard at L265, so importing it runs nothing. Its detector (L104: `tests/` prefix or `test_` basename) misses `*_test.go`, `*.spec.ts`, `*Test.java`, `e2e/`. pre-push.sh ships to user projects, so reusing it would false-warn on JS/Go/Java repos.
- Hook facts: `SCRIPT_DIR` is defined at pre-push.sh:2 (`$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)`); `set -e` at L3; git commands in the hook run in the caller's cwd (no `cd` to a repo root; the only `cd` is L45 for the validator).

Visibility (dispatch.sh): an advisory handler's stdout (L345-347) and stderr (L336-344) are both appended to `ADVISORY_NOTES` prefixed `[<handler id>]` and printed on stdout (L362-364). Whether Claude Code shows PreToolUse stdout to the model on exit 0 is UNVERIFIED and unchanged by this plan. Decision (design critic): the dispatcher prefix is NOT claimed in Done-when and NOT tested here; this package asserts only on pre-push.sh's own stdout. tests/test_dispatch_merge.py already owns the dispatcher's advisory-notes contract.

## Design

### New file .claude/operations/scripts/src-no-test.py (~110 lines, stdlib, py3.9, no module-level mutable state; constants are tuples/frozensets)
Constants copied from the CE reference `/private/tmp/claude-501/s/325522943608/scratchpad/ce-src/harness/rules/quality_gate_tests.py` (L22-67, L191-234), exact values:
- `EXCLUDE_DIRS = frozenset({"vendor", "node_modules"})`
- `DIR_MARKERS = frozenset({"tests", "test", "e2e", "__tests__"})`. CE has `{"tests","test","e2e"}` (L23); `__tests__` is a DELIBERATE addition because Jest repos keep `.js` tests there and would false-warn; it has its own table row.
- `CODE_SUFFIXES = (".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".java", ".kt", ".go", ".rs", ".cs", ".rb")` (CE L24-38, copied unchanged). This is "the code suffix set": it contains no `.md`, `.json`, `.yaml`, `.sh`, `.toml`, so those can never be source.
- `JS_TEST_SUFFIXES = (".spec.ts", ".spec.tsx", ".spec.js", ".spec.jsx", ".spec.mjs", ".spec.cjs", ".test.ts", ".test.tsx", ".test.js", ".test.jsx", ".test.mjs", ".test.cjs")` (CE L39-52).
- `HELPER_DIRS = frozenset({"helpers", "helper", "fixtures", "pages", "page_objects", "page-objects", "pageobjects", "utils", "support"})` (CE L53-65).
- `EXCLUDED_BASENAMES = frozenset({"conftest.py", "__init__.py", "helpers.py", "helper.py"})` (CE L66) and `HELPER_SUFFIXES = ("page.ts", "page.js", "page.py", "helper.py", "helpers.py")` (CE L67). Used by `is_test_path` only.
- Named test files (CE `_named_test_file`, L191-201): `test_*.py`, `*_test.py`; names ending `Test.java`, `Tests.java`, `IT.java`, `Steps.java`, `Test.kt`; `*_test.go`, `*_spec.rb`, `Tests.cs`; or any `JS_TEST_SUFFIXES` ending.

Functions:
- `is_test_path(path)`: port of CE L204-234 verbatim in logic: normalize `\` to `/`, strip `.`/empty parts, casefold for the dir/suffix checks; any part in `EXCLUDE_DIRS` -> False; name must end in `CODE_SUFFIXES` else False; named test file -> True (even inside helper dirs); else any helper dir part, `EXCLUDED_BASENAMES`, or `HELPER_SUFFIXES` -> False; else True iff some parent dir part is in `DIR_MARKERS`. The first line of the body must be exactly the `def is_test_path(path):` line (mutant anchor).
- `is_source_path(path)`: True iff (a) name ends in `CODE_SUFFIXES`, (b) no part in `EXCLUDE_DIRS`, (c) not `is_test_path`, (d) no parent dir part in `DIR_MARKERS` (so `tests/helpers/util.py` and `tests/conftest.py` are test-area support, not product source), (e) basename is not `conftest.py`, and (f) not `rv._match(path, rv.DOCS)` where `rv` is the loaded review-risk module (so `docs/x.py`, `.ai/x.py`, `.claude/plans/x.py` are not source; `*.md` is already excluded by (a)). `__init__.py` and `helpers.py` OUTSIDE test dirs remain source (real code).
- `advise(files)`: `files` is the `read_range` list of `(path, deleted)`. Deleted entries are dropped first (deleting code needs no new test). Then, with the exact shape:
  ```
  source = sorted(p for p in paths if is_source_path(p))
  if not source or any(is_test_path(p) for p in paths):
      return None
  ```
  (`or any(is_test_path(p) for p in paths)` is mutant anchor M1.) Otherwise returns the single line `ADVISORY src-without-test: N source file(s) changed, no test file changed (P1, P2, P3, +K more). Add or update a test, or ignore if the change is behavior-neutral.` Paths are repo-relative, the first three of the sorted list; `, +K more` appears only when N > 3. For one file the text is exactly `ADVISORY src-without-test: 1 source file(s) changed, no test file changed (src/app.py). Add or update a test, or ignore if the change is behavior-neutral.` The `def advise(files):` line is mutant anchor M3.
- `default_range()`: fixed fallback order, first success wins:
  1. `origin/main` if `git rev-parse --verify --quiet origin/main^{commit}` succeeds; else
  2. `main` if that verifies; for the chosen ref, `base = git merge-base <ref> HEAD`, range `<base>..HEAD` (same ref order as scripts/check-protected-differential.py:162-163; the push carries every branch commit, so merge-base, not `@{u}`, is the base);
  3. else `@{u}..HEAD` if `git rev-parse --verify --quiet @{u}` succeeds;
  4. else no range: print nothing, exit 0.
  A failing `merge-base` (unrelated histories) -> stderr skip note, exit 0.
- Import isolation: `load_review_risk()` wraps `importlib.util.spec_from_file_location("review_risk", Path(__file__).with_name("review-risk.py"))` + `exec_module` in `try/except Exception` and returns None on any failure; `main()` then prints `src-no-test: skipped (review-risk.py unavailable)` to stderr and returns 0. `is_source_path` takes the module as an argument (no module-level mutable state).
- `main(argv)`: `--range A..B` optional (else `default_range()`); whole body inside `try/except Exception` -> one stderr skip line, return 0. Always returns 0.

Known limits (stated, tested where marked T):
- A branch whose tests were pushed earlier and then pushed again with a src-only commit stays silent, because the merge-base range still contains the earlier test commit (T: `test_known_limit_tests_pushed_earlier_stay_silent`). Chosen deliberately: a `@{u}`-first range would false-warn on every follow-up push whose tests were pushed before.
- Empty range (main == origin/main, nothing unpushed) prints nothing (T).
- A repo whose default branch is `master`/`trunk` with no `origin/main`/`main` and no upstream falls silent (T for `trunk` without upstream); detached HEAD uses the same order, so it is warned only when `origin/main` or `main` exists (T) and silent otherwise.
- `.sh` and `.md` are not source, so most claudekit self-changes (bash hooks, prompts) stay silent. Intended scope, not a defect.
- review-risk.py stays unchanged (266/300 lines).

### .claude/hooks/pre-push.sh (edit)
After `check_uncommitted()` (ends before the `# Step 3` block; insert the function above `run_tests()` at L127 region, after the check_uncommitted closing brace) add exactly:
```
check_src_without_test() {
    local script="$SCRIPT_DIR/../operations/scripts/src-no-test.py"
    [ -f "$script" ] || return 0
    command -v python3 >/dev/null 2>&1 || return 0
    python3 "$script" || true
    return 0
}
```
and in `main()` add `check_src_without_test` on its own line directly after `check_uncommitted` (L246) and before the `# Run tests (blocking)` comment (L248), so it prints even when the suite later fails or stalls. stderr is deliberately not redirected (visible skip note); `|| true` keeps `set -e` (L3) from aborting; `exit_code` is never touched. bash 3.2 safe: no arrays, no `[[ =~ ]]`, no `${var,,}`.

### .claude/hooks/README.md (edit, hand-written, L108-113 "Pre-Push" Steps list)
Replace L111-113 (items 3-5) with these four lines, so the numbering follows run order:
```
3. Prints a one-line advisory when the pushed commits change source code but no test file (non-blocking, fails open; `operations/scripts/src-no-test.py`)
4. Runs `test_cmd` (blocking)
5. Runs `lint_cmd` (blocking)
6. Runs `build_cmd` (blocking)
```
(L106 "Blocking -- a failure prevents the push." stays true: the advisory is not a failure.)

gen-docs decision: `scripts/gen-docs.py` regenerates only root `README.md` (L30, L301) and `docs/HOOKS.md` (L61, REACH_FILES), and grep finds no reference to `.claude/hooks/README.md` or `operations/scripts` in it, so the expected result is `gen-docs.py --check` CLEAN with no regenerated paths. If it reports drift anyway, STOP: the frozen `Files:` list must be re-approved with the regenerated paths before they are written.

Verifier: not edited (prompt size ceilings, tests/test_agent_prompt_size.py); the audit row's "pre-push/verifier" is satisfied by pre-push. Maintainer state files (`.ai/SESSION_STATE.md`, `.ai/CHANGELOG_AI.md`) are coordinator-owned at round end, not edited here.

## Steps
1. File: .claude/operations/scripts/src-no-test.py (create) per Design. Done when: `python3 .claude/operations/scripts/src-no-test.py --range HEAD~1..HEAD` exits 0, and `python3 -m pytest tests/test_src_no_test.py -q` passes (the table and red cases are the real check, not the exit code).
2. File: .claude/hooks/pre-push.sh (edit) per Design. Done when `bash -n` and `shellcheck .claude/hooks/pre-push.sh` pass and `tests/test_src_no_test_hook.py` passes.
3. File: tests/src_no_test_helpers.py (create). Shared setup, <=90 lines, no mutable module state: `ROOT`, `SCRIPT`, `RISK`, `HOOK` paths (from `Path(__file__).resolve().parents[1]`); `git(cwd, *args)` (check=True, `GIT_CEILING_DIRECTORIES` set to the tmp parent, `GIT_CONFIG_GLOBAL=/dev/null`, author env, `commit.gpgsign=false`); `make_repo(path, branch="main")` (`git init -q`, `git symbolic-ref HEAD refs/heads/<branch>` so it works on any git version, one initial commit of `README.md`); `commit(repo, files: dict, msg, delete=())` returns the sha; `make_clone(tmp)` (bare remote + work repo with `main` pushed, so `origin/main` exists); `run_script(cwd, *args, script=SCRIPT)` returns the CompletedProcess with `ECC_HOOK_PROFILE=standard` forced in env and `stdin=DEVNULL`; `load_script(path)` (importlib, hyphenated name); `DETECTOR_TABLE` (below); `table_failures(module)` returns the list of table paths the module misclassifies.
4. File: tests/test_src_no_test.py (create, <=200 lines): detector table + advisory text + silent cases. File: tests/test_src_no_test_range.py (create, <=200 lines): default range, fallbacks, fail-open. File: tests/test_src_no_test_hook.py (create, <=200 lines): pre-push.sh integration. File: tests/test_src_no_test_mutants.py (create, <=200 lines): mutation proof. Contents in Tests.
5. File: .claude/hooks/README.md (edit) per Design.
6. File: changelog.d/ce-src-no-test.md (create): heading `### Added`, one bullet `- Added: pre-push now prints a one-line advisory when pushed commits change source code but no test file (never blocks; fails open).` Gate: `python3 scripts/build-changelog.py --check`.
7. Gates, each recorded with its output in the implementer's report: `python3 scripts/gen-docs.py --check`; `ruff check .claude/operations/scripts/ tests/`; `shellcheck .claude/hooks/*.sh`; `python3 -m pytest tests/test_src_no_test.py tests/test_src_no_test_range.py tests/test_src_no_test_hook.py tests/test_src_no_test_mutants.py tests/test_review_risk.py tests/test_structure.py tests/test_dispatch_merge.py -q`. Why the last three: `test_review_risk.py` pins the module this script imports from (nothing in it may change); `test_structure.py` (L216-273 region) binds pre-push.sh wiring in settings.json and dispatch-registry.json, which this edit must not disturb; `test_dispatch_merge.py` owns the dispatcher contract the advisory rides on. Full suite once, at the end of the round, by the coordinator.

## Tests
All behavioral, real temp git repos, run via subprocess; `ECC_HOOK_PROFILE=standard` is forced in `run_script` env. Never blocks: every case asserts `returncode == 0` (except the one hook case that sets a failing `test_cmd`, which asserts 1 and says why).

`DETECTOR_TABLE` rows `(path, is_test, is_source)`:
`tests/test_app.py` T/F; `pkg/foo_test.go` T/F; `web/a.spec.ts` T/F; `web/b.test.tsx` T/F; `src/FooTest.java` T/F; `src/FooTest.kt` T/F; `e2e/login.js` T/F; `__tests__/a.js` T/F; `lib/user_spec.rb` T/F; `tests/helpers/util.py` F/F; `tests/conftest.py` F/F; `conftest.py` F/F; `vendor/x.py` F/F; `node_modules/y.js` F/F; `src/app.py` F/T; `src/app.ts` F/T; `src/main.go` F/T; `src/Foo.java` F/T; `src/__init__.py` F/T; `docs/x.py` F/F; `README.md` F/F; `config.json` F/F; `ci.yaml` F/F; `run.sh` F/F. The rows `pkg/foo_test.go`, `web/a.spec.ts`, `src/FooTest.java`, `e2e/login.js` are the ones review-risk.py's L104 detector gets wrong.

tests/test_src_no_test.py:
- `test_detector_table`: parametrized over `DETECTOR_TABLE`, imports the script with `load_script(SCRIPT)`, asserts both booleans per row. Control for the whole table: `table_failures(load_script(SCRIPT)) == []`.
- `test_red_case`: fixture `make_repo`, base sha; commit `src/app.py` only; `run_script(repo, "--range", f"{base}..{c1}")`; asserts `returncode == 0`, `stderr == ""` and `stdout == "ADVISORY src-without-test: 1 source file(s) changed, no test file changed (src/app.py). Add or update a test, or ignore if the change is behavior-neutral.\n"`. This is also the positive control for every silent case.
- `test_more_than_three_files`: commit `src/a.py src/b.py src/c.py src/d.py src/e.py`; stdout equals the advisory with `5 source file(s)` and `(src/a.py, src/b.py, src/c.py, +2 more)`.
- `test_src_plus_test_is_silent`: commit `src/app.py` + `tests/test_app.py`; stdout `== ""`, rc 0. Control: `test_red_case`.
- `test_silent_sets` (parametrized, 4 cases: docs-only = edit `README.md` + new `docs/x.md`; data-only = `a.json`, `b.yaml`; shell-only = `run.sh`; deleted-source = base already holds `src/old.py`, c1 deletes it). For each: c1 = the set, assert `stdout == ""` and rc 0 on `base..c1`; then POSITIVE CONTROL in the same repo: c2 adds `src/ctl.py`, assert `stdout` contains `src-without-test` and `ctl.py` on `base..c2`. A crash or a mis-read repo cannot pass: the control would fail.

tests/test_src_no_test_range.py (`make_clone` fixtures; every case runs the script with NO `--range`, cwd = work repo):
- `test_branch_src_only_warns`: `checkout -b feat`, commit `src/app.py`; stdout contains `src-without-test` and `src/app.py`.
- `test_known_limit_tests_pushed_earlier_stay_silent`: on `feat` commit `tests/test_app.py`, `push -u origin feat`, then commit `src/app.py` (unpushed): `stdout == ""`, rc 0. Named as the documented limit; control: previous test.
- `test_main_with_unpushed_commits_warns_then_silent`: on `main`, commit `src/app.py` unpushed: stdout contains the advisory (range `origin/main..HEAD`); then `git push origin main` and rerun: `stdout == ""` (empty range), rc 0.
- `test_fresh_clone_empty_range_is_silent`: nothing committed after clone: `stdout == ""`, `stderr == ""`, rc 0 (control: previous test).
- `test_fallback_local_main`: plain `make_repo` (no remote at all), `checkout -b feat`, commit `src/app.py`: stdout contains the advisory (uses `main`; `origin/main` absent). Control: same repo has no remote and no `@{u}`, so only the `main` branch of the order can have produced it.
- `test_fallback_upstream_then_silent`: `make_repo(branch="trunk")` (no `main`, no `origin/main`), commit `src/app.py`; run: `stdout == ""` (no base ref, no upstream: documented limit). Then add a bare remote, `git push origin <base_sha>:refs/heads/trunk`, `git branch --set-upstream-to=origin/trunk`; rerun: stdout contains the advisory (the `@{u}..HEAD` step). The second half is the positive control for the first.
- `test_detached_head_with_origin_main_warns`: `checkout -b feat`, commit `src/app.py`, `git checkout --detach`: stdout contains the advisory.
- `test_non_git_dir_fails_open`: plain tmp dir with `GIT_CEILING_DIRECTORIES` set to its parent: rc 0, `stdout == ""`.
- `test_bad_range_fails_open_with_note`: red-case repo, `--range=nope..HEAD`: rc 0, `stdout == ""`, `"skipped" in stderr`, `"Traceback" not in stderr`; control: the same repo with the real range prints the advisory.
- `test_import_failure_fails_open_with_note`: copy ONLY `src-no-test.py` to `tmp/solo/` (no sibling `review-risk.py`), run it in the red-case repo with an explicit range: rc 0, `stdout == ""`, `"skipped" in stderr`, no `Traceback`; control: the real `SCRIPT` on the same repo prints the advisory.

tests/test_src_no_test_hook.py (bash `pre-push.sh`, no dispatcher): fixture builds a `make_clone` work repo, copies `.claude/hooks/pre-push.sh` to `<repo>/.claude/hooks/` and `src-no-test.py` + `review-risk.py` to `<repo>/.claude/operations/scripts/`, commits and pushes those on `main`, then `checkout -b feat` (so the copied files never appear in the diff). No `config.json`, so `run_tests/run_lint/run_build` skip. Each case runs `bash .claude/hooks/pre-push.sh` with cwd = repo, `stdin=DEVNULL`, `ECC_HOOK_PROFILE=standard`.
- `test_hook_prints_advisory`: commit `src/app.py` on `feat`; rc 0; `stdout` contains `ADVISORY src-without-test`; and `stdout.index("ADVISORY src-without-test") < stdout.index("Pre-push validation: PASSED")` (placement before the summary).
- `test_hook_silent_when_test_added`: also commit `tests/test_app.py`; rc 0; `"src-without-test" not in stdout`; `"Pre-push validation: PASSED" in stdout` (proves the hook ran to the end; control: previous test).
- `test_hook_without_script_is_silent`: delete `src-no-test.py` from the work tree, src-only commit; rc 0; `"src-without-test" not in stdout`; `"Traceback" not in stdout + stderr`; PASSED present (control: first test with the file present).
- `test_hook_never_blocks_on_crashing_script`: overwrite `src-no-test.py` with `raise SystemExit(7)`: rc 0, PASSED in stdout.
- `test_hook_prints_advisory_even_when_suite_fails`: write `<repo>/.claude/hooks/config.json` `{"project": {"test_cmd": "false"}}`; rc 1 (the pre-existing blocking behaviour, not ours) and the advisory still in stdout, proving it runs before `run_tests`. If the CommandValidator rejects `false` the rc is also 1 and the assertion still holds.

tests/test_src_no_test_mutants.py (mutation proof as real tests; replaces the round-1 "record in commit message" claim). Helper `_mutant(tmp_path, anchor, replacement)` reads `SCRIPT`, asserts `text.count(anchor) == 1` (anchor drift fails loudly), writes the mutated text to a fresh `tmp_path/mut/src-no-test.py` and copies `review-risk.py` beside it. A fresh path per test means no stale `.pyc` (the same-size-mutation trap).
- M1 anchor `or any(is_test_path(p) for p in paths)` -> `or False`: on the src+test fixture the clean script prints `""` and the mutant prints a line containing `src-without-test`; asserts both (so `test_src_plus_test_is_silent` would be RED against the mutant).
- M2 anchor `def is_test_path(path):\n` -> `def is_test_path(path):\n    return False\n`: asserts `table_failures(clean) == []`, `"pkg/foo_test.go" in table_failures(mutant)` (the detector table goes RED), and on a fixture of `src/app.py` + `pkg/foo_test.go` the clean script is silent while the mutant warns.
- M3 anchor `def advise(files):\n` -> `def advise(files):\n    return None\n`: on the red-case fixture the clean script prints the advisory and the mutant prints `""` (the red case is the positive control that detects a dead advisory).
Each test prints nothing extra; the implementer quotes the pytest line of this file in the commit message, nothing else.

## Validation commands
`python3 -m pytest tests/test_src_no_test.py tests/test_src_no_test_range.py tests/test_src_no_test_hook.py tests/test_src_no_test_mutants.py -q` · `shellcheck .claude/hooks/pre-push.sh` · `ruff check .claude/operations/scripts/src-no-test.py tests/` · `python3 scripts/gen-docs.py --check` · `python3 scripts/build-changelog.py --check`. Size check: `wc -l` on the script (<=300) and on each test file (<=200).

## Done when
`bash .claude/hooks/pre-push.sh` on a branch whose diff vs `origin/main` has code-suffix source files and no test file prints one `ADVISORY src-without-test: ...` line in pre-push.sh's own stdout and still exits 0 (the dispatcher's `[pre-push]` prefix is not claimed or tested); a test change, or a docs/data/shell-only or deletion-only diff, or an empty range, prints nothing; import failure, bad range and missing script fail open with a stderr note (script) or silence (missing script) and exit 0; the three mutants make the silent, table and red cases fail inside the committed tests; every silent assertion has a positive control; changelog fragment present; `gen-docs.py --check` clean; all four test files <=200 lines and the script <=300.

## Rollback
Revert the commit: one new script, one function plus one call in pre-push.sh, one README edit, one helper, four test files, one fragment. No settings, registry, schema or state touched.

## Risks
- Noise on behavior-neutral refactors: mitigated by code-suffix-only, docs/plans excluded, deletions ignored, one line, never blocks. Off switch: remove the one call in pre-push.sh.
- Two test detectors (this script and review-risk.py L104) disagree on edge cases; CLAUDE.md prefers no near-duplicates. Accepted for this package (review-risk.py is 266/300 lines, and its detector feeds review budgets covered by tests/test_review_risk.py); convergence is a separate follow-up (Owner decision 2).
- dispatch.sh runs pre-push.sh as one advisory handler; the script costs one `rev-parse`, one `merge-base` and one `git diff --name-status`, run before the suite.
- Collisions: pre-push.sh and `.claude/hooks/README.md` are shared with any other round-2 package touching pre-push. Not touched: dispatch-registry.json, tests/gate_red_cases.py, UNWIRED, lint-baseline.json, root README/HOOKS counts, INDEX.md.
- Fixture portability: tests rely on `git init` + `symbolic-ref` (no `-b`), `merge-base`, `--set-upstream-to`; all standard on git 2.x/macOS.
- UNVERIFIED: whether Claude Code shows PreToolUse stdout on exit 0 to the model; the prior-search results beyond the coordinator's summary (hits matched only on "test"); gen-docs expected-clean is derived from grep, not from a run; the CommandValidator's verdict on `test_cmd: false` (the assertion holds either way).

## Owner decisions
1. Also add a line to the verifier path? Default NO (prompt ceilings); pre-push only.
2. Converge review-risk.py's `no-tests` onto this detector? Default: keep both now; separate package (changes review budgets, needs test_review_risk.py updates).
3. `__tests__` added to the CE directory markers (deliberate deviation for Jest layouts)? Default YES, one table row.
