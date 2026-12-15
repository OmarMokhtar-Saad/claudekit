# Plan: ChaosEngine audit batch 6 - test hygiene, CI, docs

Status: draft for review
Tier: 3 (touches `install.sh` and `.claude/hooks/*`; the hook edit is a docstring only)
Branch: `fix/ce-test-hygiene` (worktree `/Users/omarmokhtar/IdeaProjects/claudekit-ce-test-hygiene`, cut from origin/main 510331b2)
Source rows: `.claude/plans/audit-ce-additions-2026-12-15.md` (rows 15, 16, 35, 36; gaps E-G1, E-M129a, E-T5, E-F3; section 3 E-D1..D5; section 8 E-F4, E-F5). Evidence in the owner's checkout: `.claude/plans/audit-ce-evidence/E/audit-E.md:57-181`.

Files: `install.sh`, `.github/workflows/security.yml`, `.claude/hooks/dod-stop-gate.py`, `.claude/hooks/README.md`, `docs/HOOKS.md`, `.ai/BACKLOG.md`, `.claude/plans/plan-ce-known-red.md`, `changelog.d/ce-docs-round2.md`, `changelog.d/ce-test-hygiene.md`, `tests/test_install_receipts.py`, `tests/test_install_git_locks.py`, `tests/_dispatch_sandbox.py`, `tests/test_dispatch_sandbox.py`, `tests/test_context_budget_gate.py`, `tests/test_security_workflow_concurrency.py`, `tests/test_ci_guard_bodies.py`, `tests/test_project_map_bidi.py`, `tests/test_concurrency_guard.py`, `tests/test_concurrency_guard_hygiene.py`, `tests/test_install_signals.py`, `tests/test_conftest_src_path.py`, `.claude/plans/plan-ce-test-hygiene.md`

(`.claude/plans/INDEX.md` is local and gitignored: not listed. No settings.json or hook-registration edit anywhere in this plan.)

## Status / next step

Nothing implemented. Next: get this plan reviewed (>=90) and recorded, then do the nine commits below in order. Each commit is one concern and writes its test first (red), then the fix (green).

## Agreed rules checked

`ck decide match` could not be run (the planner had no shell). Rules injected into this session, checked by hand:
- G-040 (split test files over 200 lines by job, no module-level mutable state): every new test goes into a NEW small file, because `tests/test_concurrency_guard.py` (~2.8k lines), `tests/test_context_budget_gate.py` and `tests/test_ci_job_layout.py` are already over the limit. Not touched: the existing `_SCRATCH` module list in test_concurrency_guard.py stays (a rewrite is out of scope); F5 only adds cleanup.
- G-027, G-034, G-041, G-042: not applicable (no UI, no Allure, no games).
- Repo hard rules 1, 2, 4, 8: plan names every path under `Files:`; no hook behaviour change; no deletes; no component-count edits.
UNVERIFIED: Phase 0 prior searches (`review-record.py rejections search`, `knowledge-ledger.py search`) were not run; no shell. The reviewer should treat prior-rejection history as unknown.

## Phase 0: design precheck

Ownership model: the test suite must never write into the checkout it runs from, and CI guard steps must be proven by executing their bodies, not by pinning text. The value of E-N1, E-F6 and E-H1 sits in three places the model does cover: `install.sh:966` (a read-only status that takes the index lock), the two dispatch helpers in `tests/test_context_budget_gate.py` (cwd and `CLAUDE_PROJECT_DIR` are the live ROOT), and `.claude/hooks/dispatch.sh:93` (`LOG_FILE="$SCRIPT_DIR/hooks.log"`, so the log lands beside whichever dispatch.sh runs). Fixing the tests means running a COPY of the hooks, because dispatch.sh has no env override for its log path. No defect in the model.

## Branch overlap

The four branches named in the brief were checked by the coordinator and are squash-merged into origin/main: `fix/install-sweep-race` (#131), `fix/test-mutates-live-guard` (#133), `chore/changelog-fragments` (#144), `harness/main-ci-fix` (#87). The planner had no shell for `git log origin/main..<branch>`; from `.git/logs/refs/heads/*` the branch commits are: install-sweep-race = "keep the lock winner alive when the sweep fails" (install.sh lock block, ~180-217, not line 966); test-mutates-live-guard = "mutate a copy of the protected guard" (tests/test_protected_differential_gate.py, audit #133, not a row here); changelog-fragments = the `changelog.d/` mechanism this plan uses; main-ci-fix = three red tests on main. None covers a row below. Every row was re-checked in the worktree (file:line below), so nothing is "already fixed on main".

## Written up (not fixed here)

| Row | Reason |
|---|---|
| E-F3 timeout lead | Closed as not reproduced in the audit (foreground: 3 passed, 13.7-15.8 s). Only the SIG_IGN gap is fixed (step 7). |
| E-H1 second source (`git stash create` under `perl alarm 5`, checkpoint-gate.sh:58-62) | Audit marks it suspected, never reproduced. No fix, and the checkpoint hook is not edited. |
| E-N1 "20 ck-checkpoint tags in the owner's checkout" | The audit itself says those are normal per-branch session tags, not from this test. |
| Owner decision: autouse conftest guard that fails when the live repo's tag list changes | Not built: a live session on the same checkout creates real `ck-checkpoint/*` tags while the suite runs, so such a guard would flake. The sandbox plus positive assertions (step 2) replace it. |

## Implementation steps

Order: commits 1 to 9. Every test name or docstring states the OLD behaviour. Run a test red BEFORE the fix is applied (write the test, run, then edit the fix file), and show the mutant red where a step names one.

### 1. E-H1 - install.sh `git status` takes the index lock (commit `fix(install): read source status without the index lock`)
- Current: `install.sh:966` `CLAUDEKIT_SOURCE_DIRTY="$(git -C "$SCRIPT_DIR" status --porcelain 2>/dev/null | head -1 || true)"`. Same call at `tests/test_install_receipts.py:234` (`["git", "-C", ROOT, "status", "--porcelain"]`).
- Root cause: `git status` refreshes the index and takes `.git/index.lock` when stat data is stale. 43 test files run install.sh from the live ROOT; a SIGKILL, timeout or xdist kill during that status leaves an empty `index.lock` (audit reproduced twice with SIGKILL, `E/lockkill.py`).
- Fix: `git --no-optional-locks -C "$SCRIPT_DIR" status --porcelain` (git >= 2.15, bash 3.2-safe). Same flag in `tests/test_install_receipts.py:234`. Line 961 and 474/869 are `rev-parse`, read-only, unchanged.
- Test: new `tests/test_install_git_locks.py`, `test_install_reads_source_status_without_taking_the_index_lock` with docstring "install.sh used plain `git status`, which takes .git/index.lock". It puts a `git` PATH shim (as `tests/test_install_signals.py:_shim` does) that appends its argv to a log and execs the real git, runs `install.sh <tmp> --minimal --yes --force` from a copy of the kit initialised as a git repo, and asserts every logged invocation that has `status` as its subcommand also has `--no-optional-locks` before it, and that at least one such call was logged (so the test cannot pass by never seeing status).
- Red: `python3 -m pytest tests/test_install_git_locks.py -q` fails before the install.sh edit (no flag), passes after. Mutant: delete `--no-optional-locks` from install.sh:966; the test fails.
- Tier 3: install.sh needs this plan approved first. Verify: `shellcheck install.sh`, `bash install.sh --help`, plus `python3 -m pytest tests/test_install_receipts.py tests/test_install_signals.py -q`.

### 2. E-N1 + E-F6 - dispatch tests write into the live checkout (commit `test(hooks): run the dispatch tests in a sandbox project`)
- Current (worktree): `tests/test_context_budget_gate.py:811-836` `test_dispatch_refuses_a_planner_edit_end_to_end` sets `env["CLAUDE_PROJECT_DIR"] = str(ROOT)` (line 829) and `cwd=str(ROOT)` (line 832); `:1010-1036` `run_dispatch` does the same (lines 1026, 1035). `DISPATCH = ROOT/.claude/hooks/dispatch.sh` (line 57).
- Root cause: `checkpoint-gate.sh:20` resolves the root with `git rev-parse --show-toplevel` from cwd, not from `CLAUDE_PROJECT_DIR`; with cwd = the checkout and `.claude/plans/` present (line 42) it runs `git stash create` and `git tag -a ck-checkpoint/<epoch>` there (N1, audit repro: `ck-checkpoint/1797329568`), and the e2e test leaves `.claude/hooks/.state/agent-spend-agent-e2e.jsonl`. `dispatch.sh:93` appends `[BLOCK]` lines to the live `hooks.log` (F6, audit E:171).
- Fix: new helper `tests/_dispatch_sandbox.py` (same underscore pattern as `_worktree_fixtures.py`). `sandbox(tmp_path)` builds `tmp_path/"proj"` containing a copy of `.claude/hooks/` (ignore `hooks.log`, `.state`, `__pycache__`, `_mutant_*`), `.claude/operations/scripts/`, `.claude/agents/planner.md` and `.claude/model-policy.json`, with NO `.claude/plans/` and NOT a git repo, so `checkpoint-gate.sh` exits 0 at line 42 and no tag is possible anywhere. It returns the project path, the sandbox `dispatch.sh` path and an env dict (hatch vars removed, `CLAUDE_PROJECT_DIR=<proj>`). Both helpers in test_context_budget_gate.py switch to it (edit lines 811-836 and 1010-1036; cwd = the sandbox project; the Edit target path becomes `<proj>/src/claudekit/x.py`).
- UNVERIFIED: which other files the PreToolUse handlers import relative to the hooks dir (profiles, `.claude/profiles/minimal`, shared.py). The implementer runs the two tests and adds whatever copy is missing; a copy is always safe, a symlink into the live tree is not.
- Test: new `tests/test_dispatch_sandbox.py`:
  - `test_dispatch_blocks_log_to_the_sandbox_not_the_live_hooks_log`: run the general-purpose spawn through the sandbox; assert `<proj>/.claude/hooks/hooks.log` exists and contains `[BLOCK] event=PreToolUse tool=Agent`; assert the live `.claude/hooks/hooks.log` size is not asserted (live sessions write it too, so it would flake).
  - `test_planner_edit_dispatch_leaves_its_spend_file_in_the_sandbox`: after the e2e planner Edit, `<proj>/.claude/hooks/.state/agent-spend-agent-e2e.jsonl` exists, and the live `.claude/hooks/.state/agent-spend-agent-e2e.jsonl` has the same mtime/absence as before the call (that file name is unique to this test, so a live session cannot change it). Docstring states: "the e2e test used CLAUDE_PROJECT_DIR=ROOT and created a git tag plus this file in the live checkout".
  - `test_sandbox_project_cannot_take_a_checkpoint`: the sandbox has no `.claude/plans`, so `checkpoint-gate.sh` run on a Tier 3 edit exits 0 and `git -C ROOT tag -l 'ck-checkpoint/*'` is the same before and after (smoke test only: live sessions may add tags concurrently, so the real proof is that the sandbox has no `.claude/plans` and is not a git repo, asserted directly: `not (proj/'.claude'/'plans').exists()` and `git -C proj rev-parse` fails).
- Red/green: mutate `sandbox()` to return the live ROOT paths (the old behaviour): the first two tests fail (no `hooks.log` in the sandbox, spend file missing). Restore. `python3 -m pytest tests/test_dispatch_sandbox.py tests/test_context_budget_gate.py -q` green.

### 3. E-L1 - security.yml concurrency has no sha (commit `fix(ci): give each push to main its own security-scan slot`)
- Current: `.github/workflows/security.yml:14-16` group `security-${{ github.workflow }}-${{ github.event_name }}-${{ github.event.pull_request.number || github.ref }}`, cancel-in-progress `${{ github.event_name == 'pull_request' }}`. `ci.yml:17` already has `|| (github.event_name == 'push' && github.sha) ||` (the #104 fix).
- Root cause: pushes to main share one group, so a pending run is replaced by the next push and a commit's scan is skipped.
- Fix: `${{ github.event.pull_request.number || (github.event_name == 'push' && github.sha) || github.ref }}` on line 15; add the same one-line comment ci.yml:16 has.
- Test: new `tests/test_security_workflow_concurrency.py`, parametrized over `ci.yml` and `security.yml`: `test_push_runs_get_one_slot_per_commit` (asserts the group ends with the same tail after the prefix; named for the old "pushes share one group on main" behaviour) and `test_only_pull_requests_cancel_in_progress` (cancel line equals `${{ github.event_name == 'pull_request' }}`). Kills the audit mutants T6 (`cancel-in-progress` -> `true`) and T6b (group -> `github.workflow`); the ci.yml parameters pass already (they pin T1/T1b).
- Red: security.yml parameter fails before the edit. Mutants T6 and T6b fail after reverting nothing else.

### 4. E-G1 - ci.yml `exit 1` guards are never executed (commit `test(ci): run the guard step bodies against bad fixtures`)
- Current: `ci.yml:266` (`exit 1` in "No --dangerously-skip-permissions in shipped assets", step starts 254), `ci.yml:296` ("Every workflow action is SHA-pinned", step 284), `ci.yml:308` ("MCP template carries no floating versions", step 299). `tests/test_ci_job_layout.py:23-52` (`MOVED`) pins only one line per step, so flipping any `exit 1` -> `exit 0`, or the pin regex `[0-9a-f]{40}` -> `{4}` (ci.yml:292), stays green (audit T3, T3a, T3c, T3d).
- Root cause: the layout test checks text, never behaviour.
- Fix: none in ci.yml. New `tests/test_ci_guard_bodies.py` imports `_named_steps` from `test_ci_job_layout` (tests dir is on sys.path, as `conftest.py:78` does for `_worktree_fixtures`; if import proves fragile copy the 8-line helper), dedents the step's `run:` block and executes it with `bash -e -c` in a tmp fixture tree:
  - `test_a_flipped_exit_1_in_the_permission_bypass_guard_goes_unnoticed`: tree with `.claude/agents/x.md` containing `claude -p --dangerously-skip-permissions`, expect rc 1 and `Forbidden` in output; a clean tree rc 0 and `OK:`; the `commands/loop-start.md` exemption rc 0.
  - `test_a_flipped_exit_1_in_the_sha_pin_guard_goes_unnoticed`: `.github/workflows/w.yml` with `uses: actions/checkout@v4` -> rc 1; with a 40-hex pin plus `# v1` -> rc 0; with a 4-hex pin (`@abcd`) -> rc 1 (kills the T3d regex mutant); a `uses: ./local` line -> rc 0.
  - `test_a_flipped_exit_1_in_the_mcp_latest_guard_goes_unnoticed`: `templates/mcp/a.json` containing `npx pkg@latest` -> rc 1, a pinned version -> rc 0.
- Mutants killed (each applied to ci.yml, test shown red, then `git checkout -- .github/workflows/ci.yml`): `ci.yml:266`, `:296`, `:308` `exit 1`->`exit 0`; `:292` `{40}`->`{4}`. Existing `tests/test_ci_job_layout.py` stays unchanged and green.
- Run: `python3 -m pytest tests/test_ci_guard_bodies.py tests/test_ci_job_layout.py -q`.

### 5. E-F4 - the bidi guard reads one file (commit `test(security): scan every bandit-scanned file for raw bidi characters`)
- Current: `tests/test_project_map_bidi.py:5-11` reads only `.claude/operations/scripts/project_map_extract.py`; `security.yml:40` runs `bandit -r .claude/operations/scripts/ src/ -ll`.
- Root cause: the guard's scope is narrower than what bandit B613 scans; a raw U+202E added to any other scanned `.py` passes the test and fails bandit on CI.
- Fix: replace the one-file test with `test_no_scanned_source_has_raw_bidi_control_characters`, walking `*.py` under `.claude/operations/scripts` and `src`, using the same ranges (U+202A-202E, U+2066-2069), reporting every offending path. Add `test_the_bidi_scan_finds_a_planted_character`: a tmp tree with a file written as `"x = '‮'\n"` (escape in the test source, the character only on disk) must be reported, which proves the scanner is live. Keep `test_sanitizer_still_strips_bidi_and_zero_width` unchanged. The existing raw-character literals in lines 11/18 stay (tests/ is not scanned by bandit).
- Red: before the edit, mutant "add a raw U+202E to `src/claudekit/__init__.py`" is green; after it the test is red; restore the file.

### 6. E-F5 + E-M129a - concurrency-guard test hygiene (commit `test(concurrency-guard): remove the scratch repo and pin the in-process env`)
- Current: `tests/test_concurrency_guard.py:659-666` `_default_cwd` does `tempfile.mkdtemp(prefix="cg-scratch-")` + `git init` and keeps it in `_SCRATCH`; nothing removes it, so one `cg-scratch-*` dir leaks per pytest process (per xdist worker). `_run_in_process` at `:669-685` does `os.environ.update(env)` (line 675); `run_guard` (`:688-711`) routes plain commands there and anything with `extra_env`/`raw`/`cwd`/`unset_profile` to a real subprocess.
- Root cause F5: no cleanup registered. Root cause M129a: `test_strict_profile_blocks` (line 789) is the only profile test that takes the in-process path, and strict blocks exactly like the default, so deleting the `os.environ.update(env)` line (audit M129a, 7 passed) changes nothing; the minimal, unset and hatch tests all pass `extra_env`/`unset_profile` and run as a subprocess.
- Fix F5: in `_default_cwd` register `atexit.register(shutil.rmtree, d, True)` when the dir is created (add `atexit`, `shutil` imports; stdlib only).
- Tests: new `tests/test_concurrency_guard_hygiene.py` (imports from `test_concurrency_guard`):
  - `test_default_cwd_scratch_repo_used_to_leak_one_dir_per_process`: run `python3 -c` with `TMPDIR=<tmp_path/t>` that imports the module and calls `_default_cwd()`; assert the child's `.returncode == 0` (so a crashed import cannot pass vacuously), then assert no `cg-scratch-*` is left in that TMPDIR.
  - `test_minimal_profile_reaches_the_in_process_runner`: `run_guard("git add -A", profile="minimal")` (no extra_env, so it runs in-process) returns 0 (advisory) where the default profile would return 2; and `run_guard("git add -A", profile="strict")` returns 2. A runner that drops its env falls back to the default profile, so the minimal case returns 2 and fails.
- Mutant M129a: `tests/test_concurrency_guard.py:675` `os.environ.update(env)` -> `pass`; the new minimal test fails (red), restore. F5 red: before the atexit line the first test finds the leaked dir.

### 7. E-F3 - SIGINT inherited as SIG_IGN (commit `test(install): reset SIGINT to default in the signalled install`)
- Current: `tests/test_install_signals.py:71-74` `subprocess.Popen([...], env=env, stdout=out, stderr=STDOUT, start_new_session=True)`.
- Root cause: when the runner is backgrounded (`( cmd & )`, `nohup`) SIGINT is ignored in the parent (audit: `signal.getsignal(SIGINT)` = 1); the child inherits it, bash cannot trap a signal ignored on entry, so install.sh's INT trap never fires and `test_signal_before_swap_cleans_staging_and_temp_files[2-130]` and `test_sigint_after_swap_keeps_new_install_and_cleans_temp_files` fail (audit: `2 failed, 1 passed`). SIGTERM unaffected.
- Fix: module function `_restore_sigint()` calling `signal.signal(signal.SIGINT, signal.SIG_DFL)`; pass `preexec_fn=_restore_sigint` to that Popen (the call already uses `start_new_session=True`; preexec_fn is fine with it; the test is serial and single-threaded).
- Test: `test_sigint_reaches_install_even_when_the_runner_ignores_it` (in test_install_signals.py, serial like the module): `old = signal.signal(signal.SIGINT, signal.SIG_IGN)`; in `try`, run the REAL signalled install exactly like `test_sigint_after_swap_keeps_new_install_and_cleans_temp_files` (:109-114, `_signalled_install(..., "ls", ".claude.bak-", signal.SIGINT)`) and assert the same rc 130 and cleanup; `finally: signal.signal(signal.SIGINT, old)`. Docstring: "Old behaviour: under a backgrounded runner SIGINT was inherited as SIG_IGN, install.sh never saw the INT and the case failed." Because the test ignores SIGINT itself, it no longer depends on how pytest was launched: dropping `preexec_fn=` from the Popen at :71 makes THIS test red in a plain foreground run (`python3 -m pytest tests/test_install_signals.py -q -k ignores_it`). Keep the cheap `getsignal` check only as an optional helper smoke test.
- Mutant: drop `preexec_fn=` from the Popen at line 71: the existing serial INT cases still fail under a backgrounded runner (command: `(python3 -m pytest tests/test_install_signals.py -q -m serial &) ; wait`, expected `2 failed` before, `3 passed` after, ~15 s each); the new test above is the primary red/green evidence (red with the mutant in a foreground run, green without); the backgrounded run is extra evidence only.

### 8. E-T5 - the PYTHONPATH guard needs PYTHONPATH unset (commit `test(conftest): prove the src export with a decoy PYTHONPATH`)
- Current: `tests/test_conftest_src_path.py:14-16` asserts `os.environ["PYTHONPATH"].split(os.pathsep)[0]` is `src`; `tests/conftest.py:36-37` prepends it.
- Root cause: when the caller already exports `PYTHONPATH=<this src>` (as every audit run did) the mutant `conftest.py:37 -> pass` is invisible; only an empty caller env is a proof.
- Fix: add `test_src_leads_pythonpath_even_when_the_caller_exports_another`: run `python3 -m pytest -q -p no:cacheprovider tests/test_conftest_src_path.py::test_subprocesses_inherit_this_checkouts_src` in a subprocess whose env sets `PYTHONPATH=<tmp_path/decoy>`; assert rc 0. Also the same child with `PYTHONPATH` removed. The nested run targets a different test, so it cannot recurse.
- Mutant T5: `conftest.py:37 -> pass`: with a decoy, the nested test sees `decoy` first and the outer test is red even when the caller exports `src`. Restore.

### 9. E-D1..D5 - stale docs (commit `docs: correct five stale claims from the CE audit`)
- D1 `docs/HOOKS.md:148`: "PreToolUse (Agent/Task, via dispatch once the owner registers it) ... ships unwired". Fact: `dispatch-registry.json:62` has a row `retry-receipt-gate` (tier blocking, matcher `Agent|Task`) and `tests/test_retry_receipt_gate.py` drives it. Change the cell to "via dispatch (registry row)" and drop "ships unwired". Re-read lines 9-13 ("Three ship unwired") in case it implies retry-receipt-gate; it names three other hooks, leave it.
- D2 `.claude/hooks/dod-stop-gate.py:14`: "Ships UNWIRED; see README.md." Fact: `.claude/settings.json:386` wires it as a direct Stop entry. Docstring change only: "Wired as a direct Stop entry in settings.json; see README.md." `.ai/BACKLOG.md:38`: "PR #154 (unmerged, unwired)" -> "PR #154 (merged, wired as a Stop entry)". VERIFIED in planning round 2: `gh pr view 154` = MERGED, "feat(hooks): fail-open DoD Stop gate (Q1, ships unwired)", so the merged wording is correct.
- D3 `.claude/hooks/README.md:182`: "(no dispatch row)". Fact: `dispatch-registry.json:115` has `dod-stop-gate` under Stop (advisory, matcher ""). Rewrite to say it has a dispatch row and is also listed as a direct Stop entry at settings.json:386; keep the `minimal` profile sentence.
- D4 `changelog.d/ce-docs-round2.md:2`: says git-workflow AND finishing-a-development-branch "now include a CI watch loop". Fact: the loop commands live only in `git-workflow/SKILL.md:177-190` (`gh pr checks --watch --fail-fast` at 180); `finishing-a-development-branch/SKILL.md:99` is one line pointing to it. Reword: "git-workflow now includes a CI watch loop after a push (...); finishing-a-development-branch points to it".
- D5 `.claude/plans/plan-ce-known-red.md:25`: cites `.ai/SESSION_STATE.md:1020` (a table separator); the push-shape row is line 1023. Change the cite to 1023 (comment of record only; the plan's `Files:` list stays one path).
- Test: docs have no executable form; a stale-claim test would be structural. Evidence instead: after the edits `grep -n "ships unwired" docs/HOOKS.md` no longer matches the retry-receipt row, `grep -n "no dispatch row" .claude/hooks/README.md` is empty, `grep -n "UNWIRED" .claude/hooks/dod-stop-gate.py` is empty; `python3 scripts/gen-docs.py --check` stays green (no counts edited). The existing `tests/` docs-drift and hook-inventory tests must pass (they read the README and docstring).
- Changelog fragment `changelog.d/ce-test-hygiene.md`: `### Fixed` with bullets for install.sh no-optional-locks, security.yml per-commit slot, plus a line that tests no longer write into the live checkout; check with `python3 scripts/build-changelog.py --check`.

## Testing strategy

Each step: write the test, run it red, apply the fix, run it green, then the targeted existing files named in the step. At the end, once, on the Pro: `python3 -m pytest tests/ -q` (one full suite, run alone), then the repo gates below. Do not run the full suite twice for the same base.

## Validation commands

```
python3 -m pytest tests/test_install_git_locks.py tests/test_dispatch_sandbox.py tests/test_security_workflow_concurrency.py tests/test_ci_guard_bodies.py tests/test_project_map_bidi.py tests/test_concurrency_guard_hygiene.py tests/test_install_signals.py tests/test_conftest_src_path.py tests/test_context_budget_gate.py tests/test_install_receipts.py tests/test_ci_job_layout.py -q
python3 -m pytest tests/ -q
ruff check src/ tests/ scripts/ .claude/operations/scripts/
mypy
python3 scripts/gen-docs.py --check
python3 scripts/gen-registry.py --check
python3 scripts/build-changelog.py --check
shellcheck install.sh .claude/hooks/*.sh
python3 scripts/gen-plan-index.py --check
git status --short   # clean except the commits; no tag created: git tag -l 'ck-checkpoint/*' unchanged
```

## Rollback

Each concern is one commit: `git revert <sha>` per step. Nothing is stateful. Step 1 is the only shipped-code change (install.sh); reverting it restores plain `git status`.

## Risk assessment

- install.sh is Tier 3 and a delivery path; the change is one flag. `--no-optional-locks` needs git >= 2.15 (2017). On an older git the command fails, `2>/dev/null | head -1 || true` swallows it, and `CLAUDEKIT_SOURCE_DIRTY` is empty: the install would then claim a clean, pinned source. Mitigation: the step 1 test runs the real git; the reviewer decides whether to gate on `git --version` (not done: macOS 3.2 toolchain ships git 2.39+).
- Step 2 is the riskiest: the copied hooks may miss a file a PreToolUse handler needs, giving a false green or red. The e2e test still asserts exit 2 plus the exact "not in planner's contract" stderr, so a broken sandbox fails loudly rather than passing. UNVERIFIED until run.
- GOD-NODE check not run (no `project-graph.json` read, no shell); `install.sh` and `dispatch.sh` are known high fan-in: install.sh is used by 43 test files, so run `tests/test_install_receipts.py` and `tests/test_install_signals.py` after step 1.
- The nested pytest in step 8 adds ~2 s; the backgrounded-runner evidence in step 7 needs ~30 s.
- No prior-rejection or knowledge-ledger hits were consulted (see Agreed rules checked).

## Code quality

New files each under 200 lines, one job each, no module-level mutable state (the sandbox is a function; tests use `tmp_path`); one helper (`_dispatch_sandbox.sandbox`) replaces two copies of the env block. Stdlib only, no new dependencies, no count edits.

HANDOFF TO: reviewer. Review focus: the Files list covers every path above, the step 2 sandbox assumptions, and whether the E-D2 BACKLOG wording is verified.
