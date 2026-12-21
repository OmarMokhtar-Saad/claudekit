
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
