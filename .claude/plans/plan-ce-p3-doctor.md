# Plan: P3 "Install + doctor" — `ck doctor --json` + install.sh project lock and guaranteed cleanup

Status: revised for review round 1 (fixes review score 86: MAJOR 1-3, MINOR 4-7). Next step: Step 1 (`install.sh` lock + EXIT trap).
Step map: Step 1 install.sh lock/EXIT trap/stale sweep (install.sh:131-153, 1029-1030) · Step 2 install tests (new `tests/test_install_lock.py` + `tests/test_install_lock_stale.py`) · Step 3 `doctor_report.py` (new) · Step 4 wire `--json` in `main.py` (438-459, 490-511, 1086-1087, 3003-3010) · Step 5 doctor JSON tests · Step 6 CHANGELOG + docs + .ai.
Branch: `ce/p3-doctor` (worktree `/Users/omarmokhtar/IdeaProjects/claudekit-ce-p3-doctor`, from origin/main). Commits: one per step pair (1+2, 3+4+5, 6).

Tier: 3 (touches `install.sh`, the delivery shell the hooks wiring depends on; plan-gate binds it to `Files:`)

Files: install.sh, src/claudekit/cli/main.py, src/claudekit/cli/doctor_report.py, tests/test_install_lock.py, tests/test_install_lock_stale.py, tests/test_doctor_json.py, CHANGELOG.md, docs/cli.md, .ai/SESSION_STATE.md, .ai/CHANGELOG_AI.md, .claude/plans/plan-ce-p3-doctor.md

## Phase 0: design precheck

Model: `ck doctor` is one function (`_doctor_checks`, main.py:481-1119) whose 64 `check(...)` call sites all funnel through one local `check()` (main.py:490-511); the value of `--json` is therefore carried by that funnel plus the closing tally (main.py:1086) — not by the human `print` lines. Install safety is carried by `install.sh` alone: `STAGING=$TARGET_DIR/.claude.staging.$$` (install.sh:132) is per-PID, so two installs on one project never collide on a staging name but DO race on the one live `.claude` swap (install.sh:787-806: `mv .claude .claude.bak-<ts>` then `mv staging .claude`). Value sits in files the model covers; no design defect.

Prior searches: run by the main session in Phase 0 (record: `/Users/omarmokhtar/IdeaProjects/claudekit/.claude/plans/phase0-chaosengine-2026-12-13.txt`, query "doctor json install lock": 9 rejection matches, 3 ledger matches). Hits are priors, not proofs. The rejection hits read are e2e-lane-a briefs about the Python `ExecutionLock` (`fcntl.flock`), a different mechanism from this mkdir lock; none concerns `install.sh`. The ledger hit `reflection-69ea5048d47c` (tests written from remembered APIs: "doctor failures print to stderr", "install.sh needs an explicit target when stdin is not a TTY") is applied here: Step 2/5 tests pass an explicit target, and Step 4.4 captures stderr as well as stdout.

## Agreed rules checked

Source: the main session's Phase 0 `ck decide match` result in the same file as above — no active rule against this work. Ids surfaced by the owner brief and whether this plan touches them: G-040 (new-project scaffold) — no, existing repo; G-041 (Allure story) — no; G-042 (HTML mock) — no, no visual work; G-034 (games tests) — no; G-036 (independent work in parallel) — no content effect, it is how the plan is executed. No supersede is needed. The implementer still runs `ck decide match --path install.sh --text "install lock trap"` before Step 1 as a freshness check and stops on any new match.

## Overview / current state (verified by reading)

- `ck doctor` (parser main.py:3003-3010: `path`, `--strict`, `--min-score`) has no `--json`. `cmd_doctor` (438-459) runs `_doctor_checks` and then prints a one-line verdict via `_doctor_verdict` (411-435). `check()` records only counts and `first_fail_cmd`/`first_warn_cmd` into `tally` (507, 511); only 7 sites declare `fix_cmd=` (e.g. 540, 572, 752, 796, 826, 839), the other ~57 carry prose `fix_hint` only. `tests/test_doctor_verdict.py` (lines 1-6, 22) pins that a verdict's next step comes ONLY from an explicit `fix_cmd` — so this plan must NOT add fallback commands to the human verdict path.
- Direct `warn()/info()` lines outside `check()` exist (main.py:676-724, 850, 912, 1064); they are not checks.
- install.sh already has: `set -Eeuo pipefail` (4); `_cleanup_on_failure` removes only the staging dir (144-148); ERR/INT/TERM traps (149-152); `rm -rf "$STAGING"` (153); a swap window that ignores INT/TERM (790); post-swap traps (814-817); `trap - ERR INT TERM` on success (1030). Explicit hand cleanup before `exit` at 418-419, 473-478, 674-677 (the ERR trap does not fire for `exit`).
- Already covered by `tests/test_install_signals.py` (INT/TERM before swap -> staging gone, lines 88-101; SIGINT after swap -> 104-116). So the INT/TERM part of (b) is DONE; the real gaps are: (1) no EXIT trap, so any future `exit N` between 154 and the swap leaks staging unless it remembers to hand-clean; (2) SIGKILL/crash/power loss leaves `.claude.staging.<pid>` forever (nothing sweeps dead-PID staging); (3) no lock, so two concurrent installs interleave on the `.claude` -> `.claude.bak-*` swap.
- No flock on macOS; bash 3.2 — use `mkdir` as the atomic lock primitive (no python, no associative arrays).

## Collision check (plan-installer-python-hooks.md)

Its `Files:` are `install.sh` + `src/claudekit/cli/main.py` (+tests); INDEX.md lists it `open`, but its fix is already on origin/main (`cp ...operations/scripts/*.py` install.sh:267; the wired-hook fail-closed check at install.sh:428-478 with message "A wired-but-missing hook blocks every tool call"). Its hunks are the hook-copy block (~244-267), the wired-hook check (~428-478) and `main.py` `_required_hook_scripts`/doctor hook checks (~738-830). This plan touches install.sh only at 131-153 (trap block), one new block before 153, and 1029-1030; main.py only at `cmd_doctor` (438-459), `check()` (490-511), the tally (1086-1087) and the parser (3003-3010). Disjoint hunks — no collision. `plan-skill-slim-wave1.md` also edits install.sh (Tier 3); UNVERIFIED whether still open — implementer rebases onto origin/main immediately before Step 1 and re-greps the line numbers cited here.

## Implementation steps

### Step 1 — install.sh: project lock, EXIT trap, stale-staging sweep
File: `install.sh` (Tier 3).
1. After the existing `trap ... TERM` line (install.sh:152) and BEFORE `rm -rf "$STAGING"` (153), add:
   - `LOCK_DIR="$TARGET_DIR/.claude.install.lock"` and `LOCK_HELD=false`.
   - `_release_lock()`: `if [[ "$LOCK_HELD" == true ]]; then rm -rf "$LOCK_DIR"; LOCK_HELD=false; fi` (use `if`, never `[[ ]] && ...` as a last command: `set -e` plus a false test would abort the trap).
   - `_on_exit()`: `if [[ -d "${STAGING:-}" ]]; then rm -rf "$STAGING"; fi; _cleanup_temp_files; _release_lock`. Silent (the ERR/INT/TERM handlers keep printing "Installation failed..."). After the swap `$STAGING` no longer exists (it was `mv`'d, 805), so this can never touch the live `.claude`.
   - `trap '_on_exit' EXIT` registered BEFORE lock acquisition, so a refused second install (LOCK_HELD still false) never removes the first install's lock.
   - `_pid_alive()`: `kill -0 "$1" 2>/dev/null && return 0; ps -p "$1" >/dev/null 2>&1`. `kill -0` fails with EPERM for a live process owned by another uid; `ps -p` succeeds for it (macOS and Linux), so such a holder counts as ALIVE. Always call it inside an `if` (set -e safe).
   - `_refuse_lock()`: `print_err "Another claudekit install is running on $TARGET_DIR (pid ${1:-unknown}). Wait for it, or remove $LOCK_DIR if that process is gone."; exit 1`.
   - `_acquire_lock()`:
     a. `if mkdir "$LOCK_DIR" 2>/dev/null; then echo "$$" > "$LOCK_DIR/pid"; LOCK_HELD=true; return 0; fi`.
     b. Held by someone: `pid=$(cat "$LOCK_DIR/pid" 2>/dev/null || true)`. If `pid` is empty or not `^[0-9]+$` (holder between mkdir and the pid write, or garbage) -> treat as held, `_refuse_lock`. If `_pid_alive "$pid"` -> `_refuse_lock "$pid"`.
     c. Dead pid: ATOMIC takeover, never `rm -rf "$LOCK_DIR"` in place. `stale="$LOCK_DIR.stale.$$"`; `if ! mv "$LOCK_DIR" "$stale" 2>/dev/null; then _refuse_lock "$pid"; fi` (`mv` of a directory to a fresh name is one `rename(2)`: of N racing takers exactly one wins, the losers get ENOENT and refuse). The winner re-reads `now=$(cat "$stale/pid" 2>/dev/null || true)`: if `now != pid` it moved a lock that a faster taker had just created, so it puts it back best-effort (`mv "$stale" "$LOCK_DIR" 2>/dev/null || true`) and `_refuse_lock "$now"`. Otherwise `rm -rf "$stale"` and `mkdir "$LOCK_DIR"` ONCE; on mkdir failure -> refuse; on success write the pid and set `LOCK_HELD=true`. Call `_acquire_lock` once.
     d. Residual window (documented in Risk): between a wrong-lock `mv` and its restore a third process could `mkdir`; it needs three racers and a sub-millisecond gap, and the live holder's own `_release_lock` is idempotent.
2. Right after acquisition (the lock makes this exclusive): sweep leftovers of killed installs, both `.claude.staging.*` and `.claude.install.lock.stale.*` (a taker killed between its `mv` and `rm -rf`): `for d in "$TARGET_DIR"/.claude.staging.* "$TARGET_DIR"/.claude.install.lock.stale.*; do [[ -d "$d" ]] && rm -rf "$d"; done` guarded so `set -e` and an unmatched glob (bash 3.2 leaves the literal pattern) are safe — use `if [[ -d "$d" ]]; then ...; fi`. Keep the existing `rm -rf "$STAGING"` (153).
3. Line 1029-1030: keep the comment but change `trap - ERR INT TERM` to leave the EXIT trap armed so the lock is released on normal completion (EXIT handler is idempotent after success; staging absent, temp files already gone). Do NOT remove the hand cleanups at 418-419/473-478/674-677 (minimal diff; the EXIT trap makes them redundant, not wrong).
4. Exit status: the EXIT handler must not change the script's exit code (it calls no `exit`); the test asserts exit codes 130/143/1/0 are preserved. `_on_exit` stays bash-3.2-safe (no `local -n`, no `[[ -v ]]`).
Done when: `shellcheck install.sh` clean; `bash install.sh <tmp> --minimal --force` exits 0 and leaves no `.claude.install.lock`; a second invocation while the first is held exits 1 with the "Another claudekit install" message and the first still completes.

### Step 2 — install tests (behavioral, new `tests/test_install_lock.py` and `tests/test_install_lock_stale.py`, each <=200 lines)
Reuse the PATH-shim technique of `tests/test_install_signals.py` (`_shim`, `_env`, `_first_install`, `_signalled_install`, lines 21-85); import them if `tests/` is on `sys.path` (no `__init__.py`; pytest prepend mode), else copy the ~25 lines (the second file imports from the first or copies the same helpers; no third copy). Force `ECC_HOOK_PROFILE` explicitly (the helpers already do). Always pass an explicit target (install.sh needs one when stdin is not a TTY). The split is by job: `test_install_lock.py` = live-lock, exit-path and release tests (1, 3, 4, 5); `test_install_lock_stale.py` = dead-holder, EPERM and race tests (2, 6, 7).
1. `test_second_concurrent_install_is_refused`: call `_first_install(tmp_path, target)` FIRST — the `git --git-dir` shim trigger only fires in the reconcile block when a prior install exists (test_install_signals.py:93-95). Then start install A with a shim that blocks at `git --git-dir` (the point used at test_install_signals.py:95, i.e. mid-staging); wait for the marker; run install B on the same target -> assert `returncode == 1`, "Another claudekit install" in output, A's `.claude.staging.<A pid>` still exists (B did not sweep it), then kill A's process group -> assert `.claude.install.lock` and all `.claude.staging.*` are gone; a third install now succeeds (rc 0).
2. (stale file) `test_stale_lock_from_dead_pid_is_taken_over`: pre-create `.claude.install.lock/pid` containing a dead pid (spawn and reap a short process to get one); install succeeds, lock removed afterwards, no `.claude.install.lock.stale.*` left.
3. `test_killed_install_staging_is_swept_next_run`: pre-create `.claude.staging.99999/junk`; install succeeds; dir gone.
4. `test_exit_path_leaves_no_staging_or_lock`: force a non-signal `exit 1` after staging exists (feed a project `settings.json` that is not a JSON object so the merge step at install.sh:415-419 fails; install a first time with `--full`, overwrite `.claude/settings.json` with `[]`, reinstall `--full --force`) -> rc 1, no staging, no lock, original `.claude/sentinel.txt` untouched.
5. `test_lock_released_on_success_and_on_sigterm`: rc 0 -> no lock; SIGTERM mid-run (reuse `_signalled_install`) -> rc 143 and no lock dir.
6. (stale file) `test_live_other_uid_holder_is_not_taken_over`: pre-create `.claude.install.lock/pid` containing `1` (init/launchd: alive, owned by root, so `kill -0` returns EPERM for a non-root user; alive under root too). Install exits 1 with "Another claudekit install", and the lock dir and its pid file are unchanged (not deleted, not moved). This pins the `ps -p` fallback.
7. (stale file) `test_concurrent_takeover_of_dead_lock_has_one_winner`: pre-create a dead-pid lock; use the Test 1 blocking shim (the winner stalls at `git --git-dir` while holding the lock, after `_first_install`); launch N=8 installs at once on the same target (threads/Popen started back to back). Assert: exactly ONE process stays running (the winner, blocked at the marker), the other N-1 exit rc 1 with "Another claudekit install" within a timeout, and `.claude.install.lock/pid` holds the winner's pid; then kill the winner's process group and assert no lock, no `.claude.staging.*`, no `.claude.install.lock.stale.*`. Repeat for 3 rounds. This is a stress test (the race is probabilistic); it is the regression for the `rm -rf`-takeover double-lock, and the implementer records one run against a deliberately naive `rm -rf "$LOCK_DIR"; mkdir` variant to see it can fail.
Done when: `python3 -m pytest tests/test_install_lock.py tests/test_install_lock_stale.py tests/test_install_signals.py tests/test_install.py -q` green. Regression proof: tests 1 and 3 fail against origin/main's install.sh (run them there once before Step 1 and record).

### Step 3 — new `src/claudekit/cli/doctor_report.py` (stdlib only)
Keep main.py (3292 lines) from growing; this module has no import of main.
- `STATUS = {True: "pass", "skip": "skip", "warn": "warn"}` mapping; anything else -> `"fail"`.
- `FIX_NEXT_FALLBACKS`: ordered `(regex, command)` list used ONLY for JSON `fix_next` when a failing/warning check carries no explicit `fix_cmd`. Implementer builds it by grepping every `check(` label (main.py:515-1049; 64 sites). Starting rules: `Git available` -> `brew install git` (darwin) / `apt-get install git`; `Bash available` -> `brew install bash`/apt; `Hooks can import claudekit` -> `pip install claudekit-agents`; `Skills profile` -> `ck skill apply`; `Skill roles` -> `ck skill roles apply`; `Unmerged kit updates` -> `ck update --show-kept`; install-integrity names (`.claude/`, `Commands installed`, `Skills`, `Skills registry`, `Script:`, `Hook:`, `settings.json`, `Hooks config.json`, `Profile declarations`, `Install version`, `Wired hooks`, `Hook helper scripts`, `Agent memory`, `Skill visibility`) -> `ck update`. Final catch-all `ck update` guarantees a non-empty command for every non-pass-non-skip entry. Platform-dependent commands reuse the `_SHELLCHECK_INSTALL` pattern (main.py:405-408) keyed by `sys.platform`.
- `build_report(records, tally, root, version, strict, min_score, exit_code, verdict, log_lines)` returns a dict: `schema_version: 1, kit_version, root, exit_code, ok (exit_code == 0), strict, min_score, score, summary{passed,warned,failed,skipped,applicable}, verdict, next (first fail's fix_next, else first warn's, else null), checks[{name,status,detail,fix_next}], log[]`. `fix_next` is a string for fail/warn and `null` for pass/skip. `detail` is the check's `fix_hint` ("" for pass).
- `error_report(msg)` for the not-a-directory path: `{schema_version:1, ok:false, exit_code:1, error: msg, checks: []}`.
- `strip_ansi(line)` for `log[]`.
Done when: `python3 -c "import claudekit.cli.doctor_report"` works with `PYTHONPATH=src`; `ruff check` and `mypy` clean (py3.9 target: no `X | Y` annotations, no `match`).

### Step 4 — wire `--json` in `src/claudekit/cli/main.py`
1. Parser (3003-3010): add `p.add_argument("--json", action="store_true", help="Emit machine-readable checks as one JSON object on stdout (exit code unchanged)")`.
2. `check()` (490-511): additionally `tally.setdefault("records", []).append({"name": name, "status": ..., "detail": fix_hint, "fix_cmd": fix_cmd})` in each of the four branches. No change to what is printed or to `first_fail_cmd`/`first_warn_cmd`, so `_doctor_verdict` and `tests/test_doctor_verdict.py` are untouched.
3. Tally (1086-1087): add `skipped=checks_skipped`.
4. `cmd_doctor` (438-459): when `args.json`, run the existing `chdir` + `_doctor_checks` block under `contextlib.redirect_stdout(buf)` / `redirect_stderr(buf)` (`ok/warn/info` use `print`, `err` resolves `sys.stderr` at call time, so both are captured), then print exactly one `json.dumps(build_report(...), indent=2, sort_keys=True)` to the real stdout and return `rc` unchanged. Wrap the captured block in `try/except Exception as exc`: on an exception under `--json`, print `error_report(f"doctor failed: {exc}")` (plus `log` = the buffer so far) as the single JSON object, return 1, and keep stderr empty (no traceback in JSON mode). Without `--json` the exception propagates exactly as today. The not-a-directory branch (446-448) prints `error_report` instead when `--json`. The human verdict line is computed with `_doctor_verdict` and stored in `verdict`, not printed separately. Stderr stays empty in JSON mode; every human line is preserved in `log[]` (this keeps the direct `warn()` registry/config lines at 676-724, 850 and the info lines 912, 1064 from being lost).
5. Non-JSON behavior must be byte-identical (assert in Step 5).
Done when: `ck doctor --json | python3 -m json.tool` succeeds in a fresh install and in an empty dir; `ck doctor` output unchanged (diff against pre-change capture).

### Step 5 — doctor JSON tests (new `tests/test_doctor_json.py`, <=200 lines)
Use the `ck(...)` subprocess helper pattern of `tests/test_doctor_verdict.py:25-29` (explicit `ECC_HOOK_PROFILE=minimal`, `PYTHONPATH=src`). Tests:
1. Uninstalled tmp dir: whole stdout parses with `json.loads`; `returncode == 1`; `stderr == ""`; entry `.claude/ directory exists` has `status == "fail"` and `fix_next == "ck init"`; `next == "ck init"`; `exit_code == 1`; `ok is False`.
2. Fresh install (`install.sh <tmp> --minimal --force` then `ck doctor --json`): schema keys present; `len(checks)` equals `summary.passed+warned+failed+skipped`; every `status` in {pass,warn,fail,skip}; `score` int in 0..100; every non-pass-non-skip has `fix_next` starting with a RUNNABLE prefix (`RUNNABLE` tuple from test_doctor_verdict.py:22).
3. Parametrized breakage on a fresh `--full` install: delete `.claude/settings.json`; delete `.claude/skills-registry.json`; `chmod -x` one wired hook; write `[]` to `.claude/hooks/config.json` -> in each case at least one `fail`, and every failing entry has a non-empty RUNNABLE `fix_next` (this is the "each failure carries one concrete fix" contract).
4. Parity: for the same project, `--json` `exit_code` equals the human run's return code, with and without `--strict` and with `--min-score 101`; `verdict` equals the last stdout line of the human run; `summary.score` equals the human "Readiness: N/100".
5. Human output regression: human run stdout still ends with the verdict regex from test_doctor_verdict.py:21 and contains no `{`-leading JSON.
6. Unit: every command in `FIX_NEXT_FALLBACKS` matches RUNNABLE prefixes; `build_report` on a hand-built records list yields `null` `fix_next` for pass/skip and the fallback for a fail with `fix_cmd=None`.
7. `--json` with a non-directory path -> JSON with `error`, rc 1.
8. `--json` when `_doctor_checks` raises (monkeypatch `main._doctor_checks` to raise `RuntimeError("boom")` and call `cmd_doctor` in-process with capsys): stdout is one JSON object with `ok is False`, `exit_code == 1`, `"boom"` in `error`; stderr empty; return value 1.
Done when: `python3 -m pytest tests/test_doctor_json.py tests/test_doctor_verdict.py tests/test_doctor_gate.py tests/test_doctor_score.py -q` green.

### Step 6 — CHANGELOG, docs, maintainer state
- `CHANGELOG.md` `[Unreleased]` (insert under line 13, same style as the entries at 15-19): "`ck doctor --json` prints one JSON object (schema_version 1: `checks[]` with `status` and a `fix_next` command on every warn/fail, `summary`, `score`, `verdict`, `next`); exit codes unchanged. `install.sh` refuses a second concurrent install on the same project (`.claude.install.lock`, mkdir-based, atomic stale-PID takeover; a lock-less older install.sh running at the same time is not protected), removes its staging dir on every exit path via an EXIT trap, and sweeps `.claude.staging.*` left by a killed install."
- `docs/cli.md` doctor section (lines 31-47): add the `claudekit doctor --json` example, a short field table, and the rule "`fix_next` is a command, never prose; absent for pass/skip". In the install section (above line 31) add a two-line note on the lock and what to do if it is stale (`rm -rf .claude.install.lock` only when the named pid is gone). Counts are never hand-edited.
- `.ai/SESSION_STATE.md`, `.ai/CHANGELOG_AI.md`: short entries (CLAUDE.md "Docs").
Done when: `python3 scripts/gen-docs.py --check` passes (no count drift).

## Testing strategy

Behavioral only: run `install.sh` and `ck doctor --json` as subprocesses and assert outcomes (Steps 2, 5). Regression-prove the install tests against origin/main's install.sh before Step 1. Full DoD at the end (once, at the tip):
```bash
python3 -m pytest tests/ -q
ruff check src/ tests/ scripts/ .claude/operations/scripts/
mypy
shellcheck install.sh .claude/hooks/*.sh
python3 scripts/gen-docs.py --check
python3 scripts/gen-registry.py --check
python3 scripts/check-context-floor.py --check
ck doctor --strict
T=$(mktemp -d) && bash install.sh "$T" --full --force --yes && ck doctor --json "$T" | python3 -m json.tool >/dev/null
```

## Rollback

`git revert` of the step commits. `install.sh`: the lock directory is created only inside the project root and removed on exit; if a revert is applied while a lock is stale, `rm -rf <project>/.claude.install.lock` and `.claude.staging.*`. The live `.claude` is never touched by any new code (EXIT handler removes only `$STAGING`, which is absent after the swap). `--json` is additive; reverting removes the flag only.

## Risk assessment

- PID liveness: `kill -0` alone returns non-zero (EPERM) for a live process owned by another uid; with a naive takeover that would delete a live holder's lock and run a second install, which is WORSE than the pre-change behavior (removing a lock someone else owns). Fixed: `_pid_alive` falls back to `ps -p`, so an EPERM holder counts as alive and the install refuses; Step 2 Test 6 pins it with pid 1. Residual: a `ps` that is missing or restricted (hardened sandbox) would make an EPERM holder look dead again; `ps` is POSIX and present on macOS/Linux, and a missing `ps` is not a supported install host.
- Takeover race: two installs that both read a dead pid used to be able to both hold the lock (`rm -rf` + `mkdir`). Fixed with an atomic `mv` to `$LOCK_DIR.stale.$$` plus a pid re-check; exactly one taker wins (Step 2 Test 7). Residual: the wrong-lock restore gap described in Step 1 (needs three racers, sub-millisecond); the lock is advisory, not a security boundary.
- PID reuse after a crash can make a stale lock look held: the install refuses with a message naming the lock path and the manual removal command; never silent data loss.
- Mid-`mkdir`/pid-write window: an empty (or non-numeric) pid file is treated as held (refuse), the safe side. If the holder dies in that window the lock stays until the user removes it by hand; the refusal message names the path and the command, so this is accepted (no auto-heal, to avoid racing a live holder that is about to write its pid).
- Older, lock-less `install.sh` (mid-rollout, or a user running a pre-change copy) does not take the lock; a new install's staging sweep (`.claude.staging.*`, under the lock) can delete that older install's live staging dir, and the older install then fails at its swap with its normal error. Accepted: the older script cannot be made to cooperate, the live `.claude` is untouched, and a re-run fixes it. Stated in the CHANGELOG line.
- `trap EXIT` + `set -Eeuo pipefail` on bash 3.2: a `[[ ... ]] && cmd` as a handler's last statement would abort under `-e`; the plan mandates `if` forms. Exit codes 130/143/1/0 are asserted in tests.
- `.claude.install.lock` is not added to the generated `.gitignore` entries (install.sh:1004-1013): it is transient and swept on the next install; a SIGKILLed install can leave it visible in `git status` until then. Left out deliberately to avoid changing gitignore-expectation tests.
- JSON `fix_next` for checks without an explicit `fix_cmd` comes from a fallback table, deliberately kept OUT of the human verdict path because `tests/test_doctor_verdict.py` pins "next step only from explicit `fix_cmd`". Risk: the catch-all `ck update` is not the precise fix for every failure (e.g. agent-memory oversize); the test asserts a runnable command exists, not that it is optimal. Implementer should replace catch-all hits found while building the table with a specific command where one exists.
- Blast radius: `main.py` is a 3292-line hub (GOD-NODE candidate; `project-graph.py` not run — UNVERIFIED); changes there are 4 small hunks plus a new module to avoid growing it.
- `plan-skill-slim-wave1.md` status unknown (see collision check).
- UNVERIFIED: whether other tests assert on `tally` keys exactly (grep `tally` in tests before Step 4); whether `tests/` has `__init__.py` (affects helper import in Step 2).

## Code quality

Stdlib only, bash 3.2/macOS-safe, py3.9 target, no runtime dependency added; one new small module (<150 lines) and two new test files (<=200 lines each); no near-duplicate helpers (shims reused from test_install_signals.py).
