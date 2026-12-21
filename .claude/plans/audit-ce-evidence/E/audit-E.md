# Area E audit (CI, test hygiene, docs claims) - PARTIAL (context limit reached)

Revision: 510331b2 via `git archive` copy at `<root>/src` (own .git, commit 0898ad9). Python used: /usr/local/bin python3.12.8, pytest 9.0.2 (repo pins <9), xdist 3.8, ruff 0.15.20 (CI pins 0.16.5). No actionlint installed; workflows checked with PyYAML parse (jobs/needs/SHA pins all OK) and by running the scripts they call. Machine load average was ~300-350 during the whole run, so any timeout is "suspected" only.
PR to topic mapping is INFERRED from plans, changelog.d and file names (the Area E plan lines list PR numbers only). Plans name: #104 concurrency, #120/#151 versions-on-linux, #134 mac-first, #159 macos-nightly-only, #142 changelog fragments.

## Coverage table
| PR | Status | Method steps / reason |
|---|---|---|
| #104 (concurrency block) | tested | method 3,5: ci.yml concurrency read, test_ci_workflow_gates run (128 passed with the other CI files); security.yml concurrency compared (finding L1) |
| #112, #115, #122, #130 | not tested: turn limit; cannot map PR number to a change without reading plan lines 1-50 (outside the ranges I was allowed); covered indirectly if they touched ci.yml/security.yml/release.yml (all three were read and parsed) |
| #120, #151 (versions on Linux) | tested | steps 3,5: test_ci_versions_job + test_ci_job_layout green; ci-ok SKIP_OK table read; `versions` job parsed |
| #134 (mac-first) / #159 (macOS nightly only) | tested | steps 3,5: `test` job only on schedule/dispatch, ci-ok accepts skip on push/pull_request only; tests green |
| #142 (changelog fragments) | tested | steps 2,5: `scripts/build-changelog.py` run through a 15-case behaviour matrix (cl_matrix.sh), `--check` run on the repo (20 files OK) |
| #159 | see above | |
| #116, #121, #129, #133, #161, #163 (test hygiene) | partly tested | tests/conftest.py (src path, reflection_env) read; test_conftest_src_path green; index.lock lead: git trace2 run STARTED (gittrace.sh -> gittrace.out, trace.json) over 96 git-using test files, NOT analysed; no result claimed |
| #158, #160, #165 (docs vs code) | partly tested | git-workflow gh flags verified against `gh --help` (fail-fast, watch, log-failed, --failed all exist); stale docs found (D1-D3) |
| #123, #136, #170 | not tested | assigned "not tested" by the plan |

## Mutation target table
| # | guard file:line | mutation | test files (grep) | result |
|---|---|---|---|---|
| T0 canary | .github/workflows/ci.yml:200 ruff step | `sed -i '' 's|run: ruff check src/ tests/ scripts/ .claude/operations/scripts/|run: true # MUTANT|' .github/workflows/ci.yml` | tests/test_ci_job_layout.py | RED: `1 failed, 53 passed` (test_moved_check_still_runs[ruff]); rootdir `<root>/src`; restored with git checkout, `54 passed` |
| T1 | ci.yml concurrency cancel-in-progress | -> `true` | test_ci_workflow_gates.py | not tested: turn limit |
| T2 | ci.yml `--cov-fail-under=85` | -> 0 | test_ci_parallel_suite.py | not tested: turn limit |
| T3 | ci.yml SHA-pin step `exit 1` | -> `exit 0` | test_ci_job_layout.py pins only the first line of the step | not tested: turn limit; predicted GREEN = gap G1 (unproven, no repro yet) |
| T4 | build-changelog.py `_released` README exemption, symlink reject | | test_changelog_release/check | not tested: turn limit |
| T5 | tests/conftest.py PYTHONPATH prepend | | test_conftest_src_path.py | not tested: turn limit |
| T6 | security.yml group (no sha for push) | | none found | gap without running (see L1) |

## Findings (each repro re-runnable from a fresh `git archive 510331b2` copy; the second fresh-copy re-run was NOT done for these because of the context limit, so treat as "repro run once in the working copy")

[D1] docs, low: `docs/HOOKS.md:148` says `retry-receipt-gate.py` "via dispatch once the owner registers it ... ships unwired", but `.claude/hooks/dispatch-registry.json:62` registers it (PreToolUse, blocking, Agent|Task) and changelog.d/ce-wire-retry-receipt.md says it is wired. Repro: `grep -n retry-receipt .claude/hooks/dispatch-registry.json docs/HOOKS.md`. Fix: update the HOOKS.md row.
[D2] docs, low: `.ai/BACKLOG.md:37-38` says PR #154 dod-stop-gate is "unmerged, unwired", but `.claude/settings.json:386` wires `dod-stop-gate.py` on Stop and ce-dod-wire.md says so. Also `.claude/hooks/dod-stop-gate.py:15` docstring still says "Ships UNWIRED; see README.md". Repro: `grep -n "dod-stop-gate" .claude/settings.json; sed -n 15p .claude/hooks/dod-stop-gate.py; sed -n 37,38p .ai/BACKLOG.md`. Fix: refresh both lines (note the BACKLOG item may still stay open for the review/delivery parts).
[D3] docs, low: `.claude/hooks/README.md` (dod-stop-gate section) says "(no dispatch row)" but `.claude/hooks/dispatch-registry.json:115` has a Stop row for dod-stop-gate with tier "advisory". Dispatch only runs PreToolUse (dispatch.sh:99), so the row is dead data, but it contradicts the README and labels a blocking gate "advisory". Fix: drop the row or fix the README.
[L1] gap/bug, low: `.github/workflows/security.yml:16` concurrency group for push events is `...-<github.ref>` with cancel-in-progress false: GitHub replaces a pending run in the same group, so back-to-back pushes to main can skip the security scan of the middle commit. ci.yml fixed this with `github.sha` for push (ci.yml:15) and a test (test_ci_workflow_gates.py) pins ci.yml only. Repro: compare `sed -n 13,17p` of the two workflows; `grep -n concurrency tests/test_ci_workflow_gates.py` shows no security.yml group test. Fix: same `(github.event_name == 'push' && github.sha)` term plus a test.
[C1] enhancement, low: `scripts/build-changelog.py` accepts a NUL byte in a fragment (`printf '### Added\n- nul\x00x\n' > changelog.d/nul.md; --check` -> `OK: 1 changelog files are well formed.`, rc 0) and would write it into CHANGELOG.md on `--release`. Fix: reject control characters in `parse`.
[C2] enhancement, low: `build-changelog.py --check|--release --root /nonexistent` returns rc 0 ("Nothing to release.") so a mistyped root passes silently. Fix: exit 2 when `--root` has no changelog.d or CHANGELOG.md for `--release`.

## Known (still open, only listed from docs)
- None re-verified for Area E.

## Suspected (no settled repro)
- `scripts/gen-kit-history.py --check` fails in the 1-commit archive copy ("stale: run gen-kit-history.py"): expected, needs release history; the CI `checks` job uses fetch-depth 0, so not a finding.
- G1 (semantic mutations inside the moved `checks` steps, e.g. SHA-pin `exit 1` -> `exit 0`, stay green because tests/test_ci_job_layout.py MOVED pins one line per step): reasoned from test_ci_job_layout.py MOVED table, mutant NOT run.
- Test hygiene lead (stale index.lock): trace run started, result not read. To finish: `python3 - <<EOF` over `<root>/trace.json` selecting events with `def_repo.worktree == <root>/src` and `cmd_name` not in status/diff/rev-parse/log/show; also `git -C <root>/src status` to see tracked files rewritten by tests.
- Machine load ~300 means no timeout was treated as a defect.

## Other results
- Gates run in the copy: gen-docs, gen-registry, gen-model-policy, check-context-floor, check-rule-owners, gen-plan-index, build-changelog, gen-agents-mirror all OK; ruff all passed; mypy (py3.12) success 76 files; shellcheck install.sh + hooks clean.
- 7 CI/changelog/conftest test files: 128 passed, rootdir `<root>/src`.
- build-changelog behaviour matrix: BOM, tab, unicode name, uppercase, subdir, symlink, .gitkeep rejected with exit 1; release twice is idempotent; read-only dir leaves fragments in place (no partial state); 400k-line fragment checks in 0.15 s.

## Isolation proof (coordinator trap)
env.sh now exports PYTHONPATH=<root>/src/src. python3 (3.12, /usr/local/bin) has NO claudekit installed unaided (ModuleNotFoundError); with PYTHONPATH: /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E/src/src/claudekit/__init__.py (under <root>). The global ck/claudekit entry points live in ~/Library/Python/3.9/bin (py3.9 install, may point at the real checkout) - not used by pytest runs here; tests insert <repo>/src into sys.path themselves. Earlier mutant canary (ci.yml, YAML read by file path, not via import) is unaffected.
PATH shim: <root>/bin/ck -> python3 + PYTHONPATH=<root>/src/src; ~/Library/Python/3.9/bin removed from PATH in env.sh (global ck imports /IdeaProjects/claudekit/src).

## INDEX.LOCK LEAD - ANSWER: CONFIRMED mechanism (type bug, severity medium, test hygiene)
Trace: GIT_TRACE2_EVENT over the 96 git-using test files (first run ~60% done, 2300 git procs). Git procs whose repo worktree == the checkout (`<root>/src`): 114, all read-only commands EXCEPT `git status --porcelain` (8 procs, ancestry bash<bash<Python = install.sh run by a test), plus rev-parse/ls-files/check-ignore/show. No add/commit/reset/stash/tag/config ever targeted the checkout; all reset/add/diff ran in temp dirs.

Culprit: `install.sh:966` `git -C "$SCRIPT_DIR" status --porcelain | head -1`. 43 test files run install.sh from the live ROOT (e.g. tests/test_install_receipts.py:22 INSTALLER=ROOT/install.sh; its test at :234 also runs `git -C ROOT status --porcelain` directly). `git status` is NOT lock-free: it refreshes the index and takes `.git/index.lock` opportunistically when stat data is stale (after any checkout, touch, or new file).

Repro (fresh copy `<root>/fresh`, scripts `<root>/lockdemo.py`, `<root>/lockkill.py`):
- `python3 -I lockdemo.py <root>/fresh` -> `polls_seeing_index.lock: 8 left_behind: False` (lock exists transiently during status).
- `python3 -I lockkill.py <root>/fresh` -> SIGKILLs `git status` while the lock exists (what a test timeout, xdist worker kill or ^C does): `stale index.lock size 0` twice, `stale_locks_produced: 2`. An EMPTY index.lock, exactly the lead's symptom.

Impact: a full-suite run on a live worktree can leave an empty index.lock if killed or timed out during an install test (seen under load ~300); while it runs, concurrent `git add/commit` in that worktree can fail with "index.lock exists".
Fix: install.sh:966 -> `git --no-optional-locks -C "$SCRIPT_DIR" status --porcelain`; same at tests/test_install_receipts.py:234; or export GIT_OPTIONAL_LOCKS=0 in an autouse conftest fixture.
Related, suspected only (not run): checkpoint-gate.sh:58 runs `git stash create` under `perl alarm 5`; SIGALRM mid-lock under load is the same stale-lock class on the live-session path.
Ruled out: other `git -C ROOT` in tests are rev-parse/cat-file (tests/test_install_receipts.py:189, tests/test_kit_update_e2e.py:51), read-only.
Caveat: the remaining ~40% of files are re-traced under the isolated env into `<root>/trace2.json` (see below if finished).

# ROUND 3 (continuation; appended)
Setup: fresh `git archive 510331b2` copies, each `git init` + base commit, under `<root>`: `r3/` (mutations) and `r4/` (finding replays). `<root>`=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E. Env: `env3.sh`/`env4.sh` (PATH shim, HOME=<root>/home, PYTHONDONTWRITEBYTECODE=1, PYTHONPATH=<root>/rN/src). Isolation proof: `python3 -c "import claudekit;print(claudekit.__file__)"` -> `<root>/r3/src/claudekit/__init__.py` and `<root>/r4/src/claudekit/__init__.py`. Python /usr/local/bin python3.12.8 (system /usr/bin/python3 is 3.9, not used; earlier rounds used 3.12 too), pytest -p no:cacheprovider. Every run below printed `rootdir: <root>/r3` and a non-zero count. Mutations driven by `<root>/mut.sh` + `<root>/mut.py` (exact-string replace, then `git checkout -- file`, tree clean after each).
Unmutated baseline (r3): 7 CI/changelog/conftest files `128 passed`.
Note: a previous tester's `trace2.sh` pytest (4 procs, `-n 4`) was still running in `<root>/src` at the start of round 3; I did not touch `<root>/src` and did not stop it.

## Mutation table (round 3, all run)
| # | guard file:line | mutation (exact) | tests run | result |
|---|---|---|---|---|
| T0 canary | ci.yml:200 ruff step | `run: ruff check ...` -> `run: true # MUTANT` | test_ci_job_layout.py | RED 1 failed/53 (round 2) |
| T1 | ci.yml:18 cancel-in-progress | `${{ github.event_name == 'pull_request' }}` -> `true` | test_ci_workflow_gates, test_ci_parallel_suite, test_ci_job_layout | RED: `1 failed, 76 passed` test_ci_concurrency_cancels_only_pull_requests |
| T1b | ci.yml:17 group push-sha term | drop `(github.event_name == 'push' && github.sha) \|\| ` | same | RED: `1 failed, 76 passed` same test |
| T2 | ci.yml:176 `--cov-fail-under=85` | -> `=0` | test_ci_parallel_suite, test_ci_job_layout, test_ci_workflow_gates | RED: `1 failed, 76 passed` test_coverage_second_pass_combines_and_checks_floor_once |
| T3 | ci.yml:296 SHA-pin step `exit 1` (2nd `exit 1` in file) | -> `exit 0` | test_ci_job_layout, test_ci_workflow_gates, test_ci_parallel_suite, test_ci_versions_job | GREEN `83 passed` = GAP (G1 confirmed) |
| T3a | ci.yml:266 permission-bypass grep `exit 1` | -> `exit 0` | test_ci_job_layout, test_ci_workflow_gates | GREEN `63 passed` = GAP |
| T3c | ci.yml:308 `@latest` MCP-pin `exit 1` | -> `exit 0` | same | GREEN `63 passed` = GAP |
| T3d | ci.yml SHA-pin regex | `[0-9a-f]{40}` -> `[0-9a-f]{4}` (pin check accepts 4-hex "SHA") | all 9 test files that mention `workflows` (727 tests, 221 s) | GREEN for the guard: `1 failed, 726 passed`; the one failure is test_fleet_skill_phase_a::...ops_engine_is_actually_clean (FileNotFoundError 'ruff': ruff not on my isolated PATH; fails identically with no mutation = harness env, not a catch) = GAP |
| T4a | build-changelog.py:219 `_released` README exemption | `if p.name != README` -> `if True` | test_changelog_check, test_changelog_release | RED: `1 failed, 42 passed` test_released_passes_on_missing_folder_and_readme_only |
| T4b | build-changelog.py:104 symlink reject | drop `entry.is_symlink() or` | same | RED: `1 failed, 42 passed` test_symlink_is_an_error |
| T5 | tests/conftest.py:37 PYTHONPATH export | line -> `pass` (PYTHONPATH UNSET in the run) | test_conftest_src_path | RED: `1 failed, 1 passed` test_subprocesses_inherit_this_checkouts_src. NOTE: with PYTHONPATH set in the caller env (as in all other runs of this audit) the same mutant stays GREEN (28 passed): the guard is only provable with PYTHONPATH unset |
| T5b | tests/conftest.py:35 sys.path.insert | -> `pass` (PYTHONPATH unset) | test_conftest_src_path | killed by collection error `ModuleNotFoundError: claudekit` (no install here; with the editable install it would import the main checkout instead) |
| T6 | security.yml:17-18 concurrency | `cancel-in-progress` -> `true` | test_ci_workflow_gates (reads SEC), test_ci_job_layout, test_ci_parallel_suite, test_ci_versions_job | GREEN `83 passed` = GAP (L1) |
| T6b | security.yml:17 group | `pull_request.number \|\| github.ref` -> `github.workflow` | same | GREEN `83 passed` = GAP (L1) |
Canary red as required (T0, T1), harness valid.

## ROUND 3 - per-PR coverage table (final; replaces the "turn limit" rows above)
| PR | Status | Method steps / evidence |
|---|---|---|
| #104 concurrency | tested | step 3: T1, T1b RED (test_ci_concurrency_cancels_only_pull_requests); security.yml side untested (T6/T6b GREEN = L1) |
| #112 shellcheck/INDEX fix | not tested | files mapped (command-guard.sh, install.sh, test_command_guard_crash, test_install_signals); no mutation or behaviour run; shellcheck clean in round 2 |
| #115 one macOS job + parallel suite | tested | T2 RED (cov floor), test_ci_parallel_suite in baseline 128 passed |
| #116 CE follow-ups | not tested | mapped only; covered only by the git trace (see N1/H1) |
| #120/#151 versions on Linux | tested | round 2 steps 3,5; test_ci_versions_job green |
| #121 reflection ledger test | not tested | mapped only; trace shows no write against the checkout from it |
| #122 bandit B613 / Linux argv | not tested | mapped only |
| #129 in-process concurrency cases | not tested | mapped only |
| #130 merge 8 jobs into one | tested | T0, T3, T3a, T3c, T3d: layout test pins one line per step (G1) |
| #133 mutate a copy of the guard | not tested | mapped only |
| #134/#159 mac-first / macOS nightly only | tested | round 2; test_macos_test_job_runs_on_schedule_and_dispatch_only green |
| #142 changelog fragments | tested | T4a, T4b RED; C1, C2 replayed; 15-case matrix (round 2) |
| #158 docs skills | partly | gh flags checked in round 2 |
| #160, #165 docs plans/backlog | not tested | docs-only; D2 touches the BACKLOG wording |
| #161 command-guard mutation hooks to tmp | not tested | mapped only |
| #163 entropy perf budget | not tested | mapped only |
| #123, #136, #170 | not tested | assigned "not tested" by plan |

## ROUND 3 - confirmed findings (each replayed from a fresh `git archive 510331b2` copy `<root>/r4`, claudekit.__file__ under `<root>/r4/src`)
[N1] bug, medium, tests/test_context_budget_gate.py:811-835 (+ .claude/hooks/checkpoint-gate.sh:50-75): `test_dispatch_refuses_a_planner_edit_end_to_end` runs `dispatch.sh PreToolUse` with `CLAUDE_PROJECT_DIR=ROOT`, cwd ROOT and an Edit of `ROOT/src/claudekit/x.py`. checkpoint-gate.sh (not blocked by the planner gate before it runs) then runs against the LIVE checkout: `git tag -l`, `git stash create`, `git tag -a ck-checkpoint/<epoch>`. The suite therefore creates a real git tag (and a `stash create` object, which takes the index lock) in whatever checkout runs it. Repro: `cd <root>/r4; git tag -l` (empty); `GIT_TRACE2_EVENT=<root>/r4-trace.json python3 -m pytest tests/test_context_budget_gate.py -k refuses_a_planner_edit_end_to_end -p no:cacheprovider` -> `1 passed`, rootdir `<root>/r4`; `git tag -l` -> `ck-checkpoint/1797329568` (annotated, at HEAD). In the earlier full trace the same tag appeared in `<root>/src` (trace2.snap.json). Fix: run that dispatch with a tmp project (copy of the hooks, like test_plan_gate_hooks.py does) or set a fresh checkpoint env/`CK_FRESH_SECONDS`; add an autouse conftest guard that fails when the live repo's tag list changes. Related, untested: the second dispatch helper at test_context_budget_gate.py:1026 uses CLAUDE_PROJECT_DIR=ROOT too (Agent payload, no tag seen).
[H1/index.lock] bug, medium, install.sh:966 and tests/test_install_receipts.py:234: replayed in r4: `lockdemo.py` -> `polls_seeing_index.lock: 28 left_behind: False`; `lockkill.py` -> `stale index.lock size 0` x2, `stale_locks_produced: 2`. NEW second source from trace2 (snapshot, 56840 lines, 4750 git procs, 97% of the run): N1's `git stash create` under `perl alarm 5` (checkpoint-gate.sh:58-62) - at load ~340 an alarm kill mid-lock leaves the same empty index.lock; not reproduced by force (suspected). Fix as in round 2 (`--no-optional-locks`) plus N1.
[G1] gap, medium, .github/workflows/ci.yml:266,296,308 and the SHA-pin regex: T3, T3a, T3c, T3d GREEN (see table). Fix: execute the moved step bodies in tests (extract `run:` text, run on a planted bad fixture) instead of pinning one line per step.
[L1] gap, low, .github/workflows/security.yml:16-18: T6, T6b GREEN; push runs on main share one group so a pending run is replaced (the #104 problem). Fix: same `(github.event_name == 'push' && github.sha)` term + a test.
[T5-note] gap, low, tests/test_conftest_src_path.py:14: the PYTHONPATH-export guard is only mutation-proof when PYTHONPATH is unset in the caller; with it set the mutant passes. Fix: the test should `monkeypatch.delenv("PYTHONPATH")` in a subprocess check.
[D1] docs, low, docs/HOOKS.md:148 vs dispatch-registry.json:62 - replayed, still reproduces.
[D2] docs, low, .claude/hooks/dod-stop-gate.py:14 (line corrected from 15) "Ships UNWIRED" and .ai/BACKLOG.md:38 "unmerged, unwired" vs .claude/settings.json:386 - replayed.
[D3] docs, low, .claude/hooks/README.md:182 "(no dispatch row)" vs dispatch-registry.json:115 (events.Stop has a dod-stop-gate row) - replayed.
[C1] enhancement, low, scripts/build-changelog.py parse: NUL byte accepted; replayed: `--check` -> `OK: 21 changelog files are well formed.` rc 0; `--release` on a copy root writes it (`1 NUL bytes in CHANGELOG.md`, rc 0).
[C2] enhancement, low, scripts/build-changelog.py main: `--check|--release|--released --root <nonexistent>` -> rc 0 ("OK: 0 changelog files...", "Nothing to release.", "OK: no changelog files left to release.") - replayed.

## ROUND 3 - dropped
- git procs `add|checkout|clean|commit|reset|restore|rm|stage|stash|switch|worktree -h` against the checkout in trace2: exit 129 usage output from the command-guard tests, not writes. Dropped.
- T3d single failure test_fleet_skill_phase_a (ruff not found): isolated-PATH artefact, same failure unmutated. Dropped as a finding.
- `gen-kit-history.py --check` failing in a 1-commit archive: expected. Dropped.
- Round 2 "Related suspected" checkpoint-gate stale-lock: now partly promoted into N1/H1 (mechanism observed, stale lock itself still suspected).

## ROUND 3 - known (plan list)
None of the plan's Known-open items intersects Area E; none re-verified.

## ROUND 3 - suspected
- Stale index.lock from `git stash create` killed by `perl alarm 5` under load ~340 (no forced repro).
- All timings (T3d 221 s, N1 test 61 s) are load artefacts (load avg ~340), record-only.
- Second CLAUDE_PROJECT_DIR=ROOT dispatch (test_context_budget_gate.py:1026) may also touch the live repo; not shown.

## ROUND 3 - Remaining (not done, stopped at turn limit)
- Per-PR behaviour/mutation runs for #112, #116, #121, #122, #129, #133, #161, #163 (mapped only).
- Which other tests besides test_context_budget_gate.py:811 run hooks with ROOT as project (trace2 identifies only this tag event; the run was at 97% when snapshotted - trace2.json may now be complete; re-run `an3.py`/`an4.py` on it).
- security.yml and ci.yml semantic mutation of remaining `checks` steps beyond T3 family.
- #158/#160/#165 docs claims beyond D1-D3.

# ROUND 4 (continuation; appended; stopped at context limit)
Setup: `<root>/r4` (fresh git archive 510331b2 + own `git init`), env `env4.sh` (PYTHONPATH=<root>/r4/src, HOME=<root>/home). `claudekit.__file__` proven under `<root>/r4/src` in every replay. Deviation: /usr/bin/python3 (3.9) has no pytest, so /usr/local/bin python3.12.8 was used, as in rounds 1-3. Every pytest run used `-p no:cacheprovider`, PYTHONDONTWRITEBYTECODE=1, rootdir <root>/r4. I did not touch `<root>/src` (trace2). Load average ~450, so all timings are record-only.

## Baseline, unmutated r4 (all 12 files run, one by one; `base4.sh` -> `base4.out`)
command_guard_crash 16 passed; conftest_src_path 2; decisions 14; session_start_hygiene 2; reflection_ledger 63; project_map_bidi 2; session_model_argv 4; concurrency_guard 3786 passed 73 skipped (250 s); delivery_contract_smoke 2; protected_differential_gate 2; entropy_stopwords 12; install_signals 1 passed, 2 FAILED = HARNESS ARTEFACT (see F3).

## Per-PR coverage table (round 4)
| PR | status | evidence |
|---|---|---|
| #112 | tested | `shellcheck -S warning` on command-guard.sh + install.sh: rc 0, no output. test_command_guard_crash 16 passed. Mutant M112a (drop the `-ne 2` verdict exclusion, command-guard.sh:118): see batch4.out (queued/running at the limit). install_signals: F3. |
| #116 | tested | CLI replay (F2), hygiene/decide mutants M116a/b/c queued in batch4.out. conftest src-path guard already T5 (round 3). |
| #121 | NOT tested (not run) | planned: delete `"CLAUDE_PROJECT_DIR": str(project)` at tests/conftest.py:69 and check `git status` for a rewritten tracked reflection-*.md plus which test dies. Baseline 63 passed and tree clean (`git status` empty, no tag) after the unmutated run. |
| #122 | tested | behaviour canary F1 (real `ps` on a 6 KB-argv process); `-ww` removal has NO behavioural effect on macOS with a pipe (still returns `fable-late`), pinned only by unit test test_ps_is_called_with_ww. Bidi gap F4. Mutant M122a queued. |
| #129 | partly | baseline 3786 passed. Leak F5 read from code (tests/test_concurrency_guard.py:661-666, no cleanup); M129a queued. |
| #133 | NOT mutated | read: test copies gate + shared.py into tmp_path and mutates the copy (tests/test_protected_differential_gate.py:57-74). Unmutated run left r4 clean. Live-file-mutation canary not run. |
| #161 | tested by read + queued M161a | guard test tests/test_command_guard_crash.py:261 pins `HOOKS not in mutant.parents`. |
| #163 | tested | `_perf_budget_s` = 2.0 plain, 10.0 only under real `--cov` (CTracer present); `pytest-cov` installed does NOT flip it without `--cov`. Mutant "budget stays 2.0 when traced": 3/3 runs PASSED (traced time 1.2-1.3 s < 2.0) = the traced branch is not pinned (record only: load-dependent flake fix, no deterministic test possible). |
| #158 | tested (docs) | see D4 |
| #160 | tested (docs) | all four claimed fixtures verified against the live validator: P1 H08/H10 allowed only in unsafe mode (safe refuses); P2 H11 allowed in both; P3 H15-py both, H15-bash/env unsafe; P4 H16/H17/H19 unsafe. Claims TRUE. |
| #165 | tested (docs) | see D5 |

## ITEM 2: second `CLAUDE_PROJECT_DIR=ROOT` dispatch (tests/test_context_budget_gate.py:1010-1034 `run_dispatch`) - ANSWER: yes, writes into the live checkout, but only gitignored files, no tag
Code read: the payload is tool `Agent` (not Edit/Write), so checkpoint-gate.sh:30-34 exits 0 before any git call: NO tag. context-budget-gate with a main-session transcript (name `session.jsonl`, not under `/subagents/`) and 1000 tokens writes no state. review-round-cap writes only for `subagent_type == code-reviewer`; the tests use `general-purpose` / `planner`. BUT dispatch.sh:372 `hlog "BLOCK" ...` appends to `$SCRIPT_DIR/hooks.log` (the live checkout's `.claude/hooks/hooks.log`, gitignored by `*.log`), and `2>>"$LOG_FILE"` (dispatch.sh:285,326) creates it on any call. Replayed in r4: deleted hooks.log, ran `test_dispatch_blocks_a_general_purpose_spawn` + `test_dispatch_allows_a_scoped_spawn` (2 passed): hooks.log = `[dispatch] [BLOCK] event=PreToolUse tool=Agent merged=DENY`, `git status` empty, no tag.
Extra for N1: N1's test (test_context_budget_gate.py:811-835) ALSO leaves `.claude/hooks/.state/agent-spend-agent-e2e.jsonl` (86 bytes) in the checkout (seen in r4 after the baseline run; gitignored `.claude/hooks/.state/`). Not a tag, but a second live-tree write from N1.
[F6] hygiene, low, tests/test_context_budget_gate.py:1010-1034 + dispatch.sh:285/372: the dispatch tests append a BLOCK line to the live hooks.log. Fix: `env["CLAUDE_PROJECT_DIR"]` and a copied hooks dir (or `LOG_FILE`) under tmp_path.

## NEW FINDINGS (each replayed in r4)
[F1] bug, low, .claude/hooks/session-model.py:37-43 (`_args_from_ps`, macOS path): `ps -o args=` output is whitespace-split, so a quoted argument containing `--model x` is read as the model. Repro (`<root>/canary122.py`, run `python3 canary122.py r4/.claude/hooks/session-model.py` with env4): a process started with `--append-system-prompt "note --model injected" --model real` -> `_from_argv` returns `injected`. Output: `quoted-fake-flag from_argv -> injected`. The long-argv case (6 KB before `--model`) is fine: `from_argv -> fable-late`. Fix: ps cannot keep argv boundaries; take the LAST `--model` token, or on macOS read `sysctl kern.procargs2`. Also: dropping `-ww` changes nothing when stdout is a pipe (verified with a copy `<root>/m122`), so the "-ww stops truncation" docstring is unobservable here.
[F2] enhancement, low, src/claudekit/cli/main.py:2495-2498 (`decide match`): replay `<root>/t116/run.sh`: `ck decide match merge main` -> argparse rc 2 `unrecognized arguments: main` (only ONE positional word accepted; text with a leading `-` also rc 2); `match "   "` -> rc 0, silent no hits (whitespace-only text is not refused, unlike `""` which gives rc 1); `match --text "merge x" zzz` silently ignores `zzz`. Fix: `nargs="*"` joined, `text.strip()` before the empty check, and refuse when both are given.
[F3] gap, low-medium, tests/test_install_signals.py:66-90 (`_signalled_install`, serial tests): when the runner has SIGINT set to ignore (any `( cmd & )` background subshell; measured `signal.getsignal(SIGINT)` = 1 there, default_int_handler in foreground), Popen children inherit SIG_IGN, install.sh's INT trap can never fire, and `test_signal_before_swap_cleans_staging_and_temp_files[2-130]` and `test_sigint_after_swap_keeps_new_install_and_cleans_temp_files` FAIL (my background baseline: `2 failed, 1 passed in 74.78s`); SIGTERM variant passes. Repro: `(nohup <root>/base4.sh &)`. Fix: `preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL)` in the Popen. NOT re-run in foreground (not done).
[F4] gap, low, tests/test_project_map_bidi.py:8-11: the raw-bidi guard reads ONE file (project_map_extract.py), but security.yml:40 runs bandit on `.claude/operations/scripts/ src/`. A raw U+202E added to another scanned file passes the test (not mutated; code read; r4 scan found 0 raw bidi hits in those dirs, only in tests/ where the test file itself and test_project_map.py hold them). Fix: scan both directories.
[F5] hygiene, low, tests/test_concurrency_guard.py:661-666: `_default_cwd` creates `tempfile.mkdtemp(prefix="cg-scratch-")` + `git init` and never removes it (no rmtree/finalizer; grep shows only `_SCRATCH`). One leaked dir per pytest process (per xdist worker). Not run with TMPDIR redirected (the check was planned). Fix: a session fixture that rmtree's it.
[D4] docs, low, changelog.d/ce-docs-round2.md says "git-workflow AND finishing-a-development-branch now include a CI watch loop"; the loop (commands) exists only in git-workflow/SKILL.md:177-190; finishing-a-development-branch/SKILL.md:99 holds one line pointing to it. The four verification-before-completion checklist items exist (gate-and-traps.md:80-83) and `.agents/` mirrors differ only by frontmatter/path. Rest of the gh flags were checked in round 2.
[D5] docs, low, .claude/plans/plan-ce-known-red.md:25 cites `.ai/SESSION_STATE.md:1020` as a red-trunk hit; line 1020 is a table separator (`|---|---|`), the push-shape row is at line 1023. All other cited anchors verified: failure-classify.py:141 `classify(text, status)`, header line 18 "no state"; loop-operator.md:35-40 trigger table; ci.yml:3-7 push on main; CLAUDE.md:16 "zero failures tolerated"; review/tasks/011:29 and 012:42.

## Not tested
#121 mutation (planned, not run); #133 live-file mutation; #112 install_signals in foreground; M-series results (M112a, M116a/b/c, M122a, M129a, M161a) were running via `<root>/batch4.sh` -> `<root>/batch4.out` (only `### M112a mutated` printed at the limit; the script restores each file with `git checkout` and removes `.claude/hooks/_mutant_*`; read batch4.out for the results and run `git -C <root>/r4 status --short` to confirm the tree is clean). F5 TMPDIR demonstration.

# ROUND 5 (main session: batch4 results read from batch4.out; r4 tree clean after)
| Mutant | Target | Result |
|---|---|---|
| M112a | command-guard crash path | RED (3 test_command_guard_crash fail) |
| M116a/b/c | cli/main.py | RED (1 fail each) |
| M122a | #122 | RED |
| M161a | test_command_guard_crash HOOKS vs hooks tmp dir | RED |
| M129a | tests/test_concurrency_guard.py `os.environ.update(env)` -> `pass` | GREEN: 7 passed (-k minimal/strict/unset/hatch). Test gap (low): those tests pass without the env they claim to set, so profile/env behaviour (#129) is not pinned. |
Still not done: #121 mutation, #133 live-file mutation, install_signals foreground rerun, F5 TMPDIR demo.
