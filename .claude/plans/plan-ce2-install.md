# Plan: ce2-install (batch I: install.sh rows D-D8, D-D9, D-D10)

Status: ready for re-review (revision 2: panel Majors fixed, owner answers folded in)
Tier: 3 (install.sh is Tier 3 source)
Plan-Id: ce2-install
Branch: fix/ce2-install (worktree claudekit-ce2-install, from origin/main 755b0cd5)

Files:
  `install.sh`
  `tests/test_install_signals.py`
  `tests/test_install_signals_window.py`
  `tests/test_install_lock_identity.py`
  `tests/test_install_lock_identity_env.py`
  `docs/cli.md`
  `changelog.d/fix-ce2-install.md`

## Agreed rules checked
`ck decide match` was run for the batch topics (install lock, signal traps, pid identity): no project rule matched; only G-027 (general goal flow) matched on one query. No contradiction. The takeover-lock leftover is settled by design and not reopened: no step changes sweep, mutex or leftover handling. bash-3.2-safe shell. G-040 (test files under 200 lines, split by job, one helper for repeated checks) is followed: new tests go in three new small files and `test_install_signals.py` grows by about 20 lines (147 now).

Phase 0 priors (`review-record.py rejections search "install lock"`, `knowledge-ledger.py search`): matches are unrelated slugs (agent-memory-learning, generic reflections); nothing about install-lock signals or pid identity. A miss is unknown, not proof, so every claim below was re-read in the worktree.

## Phase 0: design precheck
Model: `install.sh` owns one per-project lock directory `.claude.install.lock` (holder pid in `pid`), one takeover mutex, and one staging dir `.claude.staging.$$`. Cleanup runs through the `EXIT` trap (`_on_exit`, install.sh:170-177) plus signal traps (154-157, 902, 928-929, 1149). The value of all three rows sits in install.sh and the lock/signal tests, all in the file list. No Python source is involved. `docs/cli.md:31-33` documents the manual `rm -rf` recovery that D-D10 shrinks.

## Overview
Rows, current lines (re-read in this worktree), root cause, outcome:

| Row | Current line | Reproduces now? | Plan |
|---|---|---|---|
| D-D8 | install.sh:154-157 (ERR/INT/TERM only), 902, 928-929, 1149 | Yes by reading: no QUIT or HUP trap; bash skips the EXIT trap on SIGQUIT, so lock + staging leak (rc -3). HUP prints no message | Fix |
| D-D9 | install.sh:214 and 217 (`_refuse_lock "$pid"` in the `$take` branch) | Yes by reading: message names `$pid` (dead lock holder), blocker is the takeover holder `$tpid` | Fix |
| D-D10 | install.sh:205 `elif _pid_alive "$pid"`; `_pid_alive` 178-181 is liveness only | Mechanism yes (live unrelated pid in lock = permanent refuse); real pid reuse not forcible, so the test swaps a live foreign pid into a killed install's lock | Fix, fail-safe |

Left alone and written up: `_refuse_lock "$pid"` at install.sh:226 and 232 (race-only paths, no deterministic test), and pid reuse of the takeover mutex pid (install.sh:213; the mutex lives for milliseconds).

## Alternatives considered
- D-D10 identity: (1) CHOSEN: record the holder's start time next to its pid; only a proven mismatch takes over. Portable (`/proc` or `ps`), bash 3.2, no new runtime state. (2) Documented-manual (`rm -rf`): zero risk, but the lock refuses forever until a human acts; owner declined it. (3) `flock`: absent on macOS. (4) Heartbeat/mtime token: needs a background writer the installer does not have. (5) Pid + hostname record: does not detect reuse on one host.
- D-D8 signals: (1) CHOSEN: trap QUIT + HUP wherever INT/TERM are trapped, same cleanup and exit codes 131/129. (2) QUIT only: leaves HUP (closed terminal) with no message; HUP was already cleaned by the default action, so the gain is the message only, accepted by the owner. (3) `setsid`/`set -m` wrapper: changes process-group behaviour for every install.
- D-D9: (1) CHOSEN: pass `$tpid` (the real blocker; empty prints "pid unknown"). (2) Generic message with no pid: loses the useful pid for the live-takeover case.

## Scope
In: the three rows, their tests, a one-line doc tweak, a changelog fragment. Out: takeover mutex design and leftover, sweep glob (install.sh:259-260), SIGKILL (untrappable; next-run sweep recovers it), Windows, any Python source.

## Prerequisites
Worktree on fix/ce2-install. Tests run on the Pro via `ck-bg` (targeted), full suite once in the main session. Plan reviewed >= 90 and recorded before any install.sh edit (plan-gate).

## Implementation steps

### Step 1 - D-D8: trap QUIT and HUP everywhere INT/TERM are trapped
Step files: install.sh. Four sites:
1. After line 157 add `trap '_cleanup_on_failure; exit 131' QUIT` and `trap '_cleanup_on_failure; exit 129' HUP`. `exit` runs the EXIT trap, which releases the lock (same as INT/TERM).
2. Line 902: `trap '' INT TERM` becomes `trap '' INT TERM QUIT HUP` (the swap window must ignore them too).
3. After line 929 add post-swap handlers for QUIT (exit 131) and HUP (exit 129) with the same "Interrupted after the swap ..." text as INT (line 928).
4. Line 1149: `trap - ERR INT TERM` becomes `trap - ERR INT TERM HUP` followed by `trap 'exit 131' QUIT`. After success bash still skips the EXIT trap on an untrapped QUIT; `exit` inside the trap re-arms the lock release. HUP/INT/TERM defaults already run the EXIT trap.
Bash 3.2: signal names are accepted by `trap`; a signal ignored on entry (nohup) stays ignored, existing behaviour for INT.
Done when: `shellcheck install.sh` clean; Step 4 signal tests green.

### Step 2 - D-D9: name the real blocker
Step files: install.sh. Line 214: `_refuse_lock "$pid"` becomes `_refuse_lock "$tpid"`. Line 217 (young pid-less takeover mutex): `_refuse_lock "$tpid"`; `tpid` is empty there, so `_refuse_lock` prints `pid unknown` (`${1:-unknown}`, line 187). Lines 226/232 untouched.
Done when: Step 4 D-D9 tests green.

### Step 3 - D-D10: identity, not just liveness, for the lock holder
Step files: install.sh. Design: record the holder's start time next to its pid; a live pid whose start time differs is a reused pid (stale lock). Fail-safe: only a PROVEN mismatch takes the lock over; anything unknown keeps today's refuse (a false "reused" would run two installs at once, worse than the manual `rm -rf`).
- New helper `_proc_start pid` (after `_pid_alive`, line 181): prints `proc:<field 22 of /proc/<pid>/stat>` when readable (Linux; strip through the LAST `) ` with awk `sub(/^.*\) /,"")` then print `$20`, because the comm field may contain spaces and parentheses); otherwise `ps:<$(TZ=UTC LC_ALL=C ps -o lstart= -p pid)>` trimmed (macOS/BSD; TZ and locale pinned so runs in different environments render identically); prints nothing when unavailable. `if` forms and an explicit `return 0` so `set -eE` and the ERR trap never fire.
- New helper `_pid_reused pid`: reads `$LOCK_DIR/start`; returns 1 (not proven) when the record is empty/missing (older locks, pid written before start), when the current `_proc_start` is empty, or when the `proc:`/`ps:` prefixes differ; returns 0 only when both are present, same kind, and differ.
- New helper `_write_lock_record` writes `start` first, then `pid` (a visible pid always has its start file); replaces the two `echo "$$" > "$LOCK_DIR/pid"` at lines 194 and 248 and sets `LOCK_HELD=true` as today. A failed `ps` writes an empty `start`, harmless.
- Line 205: `elif _pid_alive "$pid"; then` becomes `elif _pid_alive "$pid" && ! _pid_reused "$pid"; then`. A reused pid falls through to the existing takeover path unchanged.
Bash 3.2: no associative arrays, `[[ -v ]]`, `${var,,}`; awk/ps flags exist on macOS and Linux.
Done when: Step 4 D-D10 tests and all existing `test_install_lock*.py` stay green.

### Step 4 - tests (red -> green; docstrings state the old behaviour)
Assertions on rc, the lines named below and on-disk state only (SIGQUIT can make children print "Quit: 3" or write cores); shims run `ulimit -c 0`.

**tests/test_install_signals.py** (modify, stays < 200 lines):
- `_restore_sigint` also resets SIGQUIT and SIGHUP to SIG_DFL (a backgrounded runner inherits them ignored).
- `_shim(..., quiet=False)`: with `quiet=True` the shim first runs `trap '' INT TERM QUIT HUP` (the ignore is inherited by its `sleep`) and sleeps 1 s instead of 30, so the signal lands inside the window and nothing but install.sh reacts to it.
- `_signalled_install(..., bash_env=None)`: `shim_name=None` skips the shim; `bash_env` (file path) is exported as `BASH_ENV`.
- Parametrize `test_signal_before_swap_cleans_staging_and_temp_files` with `(SIGQUIT, 131)` and `(SIGHUP, 129)`; add `assert not (target / ".claude.install.lock").exists()`. Old behaviour: SIGQUIT rc -3 with lock and staging leaked, HUP exit without "Installation failed".
- Parametrize the post-swap test (line 116) with `(SIGINT, 130)`, `(SIGQUIT, 131)`, `(SIGHUP, 129)` (covers 1.3): "Interrupted after the swap" in out, one `.claude.bak-*`, no lock, no temp files.

**tests/test_install_signals_window.py** (new, imports `_first_install`, `_signalled_install` from `test_install_signals`):
- `test_signal_inside_swap_window_is_ignored[QUIT|HUP]` (covers 1.2, line 902): quiet shim on `mv` with trigger `.claude.bak-` (the `mv "$FINAL_DEST" "$BACKUP"` at 905 is the first call carrying that text; the `$BACKUP/runtime` mv at 913 may re-trigger a 1 s pause, harmless). Signal sent once after the marker. Assert rc 0, "Installation failed" not in out, `.claude/agents` exists, exactly one `.claude.bak-*`, no lock, no staging. Old behaviour with the trap list not extended: the new QUIT/HUP trap fires inside the window, `_cleanup_on_failure` deletes staging after `.claude` moved to `.bak`, rc 131/129 and no live `.claude`.
- `test_signal_after_success_releases_lock[QUIT|HUP]` (covers 1.4, line 1149): a `BASH_ENV` file defines `echo()` that, when its argument contains "Start using ClaudeKit" (line 1199, printed after the traps are re-set), writes the marker and runs `sleep 30`, otherwise `builtin echo "$@"`. Signal the group at the marker. Assert the new `.claude` is live, no lock, no staging; QUIT: rc 131 (old: -3 with the lock leaked); HUP: rc 129 or -SIGHUP (bash re-raises). The implementer records which rc bash 3.2/5.x gives.
Red check (recorded in the PR body): with Step 1 reverted the QUIT/HUP cases fail; mutants (g) drop QUIT/HUP from line 902: window tests fail; (h) drop the `trap 'exit 131' QUIT` at 1149: the after-success QUIT test fails on the leaked lock; (i) drop the post-swap HUP handler: the HUP post-swap case fails.

**tests/test_install_lock_identity.py** (new, imports `run_install`, `make_lock`, `dead_pid`, `make_blocking_env`, `start_blocked`, `wait_for`, `kill_group`; stays < 200 lines). A local helper `_reused_pid_lock(tmp_path)` (blocked real install, wait for marker, `kill_group`, sleep 1.1 s so the start second and tick differ, start `sleep 300`, overwrite `pid` with the sleep pid; returns target + sleeper; cleanup kills the sleeper) serves tests 6 and 8.
1. `test_refuse_names_live_takeover_holder_not_dead_lock_pid` (D-D9): lock pid dead, `.claude.install.lock.takeover/pid` = live `sleep`. rc 1, `"(pid %d)" % live` in output, dead pid not in output, takeover dir still present (leftover by design).
2. `test_refuse_for_young_pidless_takeover_mutex_says_pid_unknown` (D-D9, line 217): dead lock pid, empty fresh takeover dir. rc 1, "pid unknown", dead pid absent.
3. `test_lock_records_holder_start_while_held`: blocked real install; `.claude.install.lock/start` exists, non-empty, starts with `proc:` or `ps:`.
4. `test_live_holder_with_matching_start_is_still_refused` (guard): own `start_blocked` + `wait_for` in try/finally with `kill_group` (no dependence on test 3). Second install: rc 1, "Another claudekit install", lock dir content unchanged.
5. `test_live_pid_without_start_record_is_still_refused` (guard, legacy lock): live sleep pid, no `start` file: rc 1, pid unchanged.
6. `test_reused_pid_lock_is_taken_over` (D-D10; old: permanent refuse): `_reused_pid_lock`, then `run_install(..., "--minimal", "--force")`: rc 0, lock gone, no staging, `.claude` exists.
7. `test_start_record_of_other_kind_is_not_a_mismatch`: live sleep pid, `start` = `bogus:1`: rc 1.
8. `test_takeover_install_records_its_own_pid_and_start` (covers `_write_lock_record` at the takeover site, line 248): `_reused_pid_lock`, then a second blocked install (separate bin dir: `make_blocking_env(tmp_path / "second")`). While it is blocked, `pid` is that install's pid (not the sleeper's) and `start` is non-empty and differs from the stale record.

**tests/test_install_lock_identity_env.py** (new, < 200 lines):
9. `test_start_record_does_not_depend_on_tz_or_locale` (covers the TZ/LC_ALL pin): holder install blocked with `TZ=Asia/Tokyo LC_ALL=C`; second install run with `TZ=America/Los_Angeles LC_ALL=en_US.UTF-8` (falls back harmlessly if the locale is absent). rc 1, "Another claudekit install". On Linux the `proc:` source is TZ-independent so the test passes trivially there; it is red on macOS/BSD when the pin is removed (mutant d, run on the Pro).
10. `test_proc_start_parses_comm_with_spaces_and_parens` (Linux only, `skipif not Path("/proc/self/stat").exists()`): copy `sleep` to a file named `a) 1 2 b`, run it, write `start` = `proc:<field 22 computed in Python via rpartition(") ")>`, lock pid = that process. rc 1 (refused: parse matches). A naive `$22` split would mismatch and take over (mutant f).
11. `test_unavailable_identity_source_is_refused_not_taken_over`: blocked holder, then second install with a PATH shim `ps` that prints nothing and exits 1. rc 1 (fail-safe; on Linux `/proc` is still used and also refuses).
Red check (mutants, run by the implementer and recorded in the PR body): (a) revert line-205 condition: test 6 fails; (b) `_pid_reused` returns 0 whenever a record exists: tests 4, 7, 11 fail; (c) revert Step 2 args: tests 1 and 2 fail; (d) remove `TZ=UTC LC_ALL=C` (macOS): test 9 fails; (e) line 248 keeps `echo "$$" > pid`: test 8 fails; (f) naive `$22` parse: test 10 fails.

### Step 5 - doc and changelog
- docs/cli.md:31-33: a lock whose pid now belongs to a different process (reused pid) is taken over automatically on Linux and macOS; the manual `rm -rf` remains for locks written by older installers.
- changelog.d/fix-ce2-install.md (format per changelog.d/README.md):
  ```
  ### Fixed
  - install.sh now releases its lock and staging dir on SIGQUIT and SIGHUP (they leaked on SIGQUIT), names the real blocker when a takeover is in progress, and takes over a lock whose pid was reused by an unrelated process instead of refusing forever.
  ```
  Check: `python3 scripts/build-changelog.py --check`; use an existing `### Fixed` title if `[Unreleased]` uses another.

## Testing strategy
Behavioural: every test runs the real installer in a tmp project and asserts exit code, output text and on-disk lock/staging state. Targeted: `ck-bg python3 -m pytest tests/test_install_signals.py tests/test_install_signals_window.py tests/test_install_lock.py tests/test_install_lock_stale.py tests/test_install_lock_sweep.py tests/test_install_lock_identity.py tests/test_install_lock_identity_env.py -q` (`serial`-marked: no xdist). Full suite once, main session.

## Validation commands
`shellcheck install.sh .claude/hooks/*.sh`; `ruff check src/ tests/ scripts/ .claude/operations/scripts/`; `python3 scripts/build-changelog.py --check`; `python3 scripts/gen-docs.py --check`; `python3 scripts/gen-plan-index.py --check`; `/bin/bash -n install.sh` on macOS (system bash is 3.2).

## Rollback plan
Single PR on fix/ce2-install; `git revert` restores the old lock behaviour. A lock written by the new installer carries one extra `start` file, which an old installer ignores (it only reads `pid`), so mixed versions interoperate.

## Owner decisions (answered 2026-12-16)
1. D-D10: implement start-time identity (picked). Visible effect on a normal install: none; only a case that used to refuse forever now proceeds. Risk (a false "reused" verdict) is bounded by the fail-safe rule and the pinned TZ/locale and `/proc` tick source.
2. D-D9: the young pid-less takeover case prints "pid unknown" instead of the dead lock pid (accepted).
3. D-D8: trap QUIT and HUP (accepted).

## Risk assessment
- Touches the lock path every install runs. Mitigated by keeping every existing lock test unchanged and adding guards 4, 5, 7, 11.
- `ps -o lstart=` has 1 s resolution; same-second reuse is treated as the same process (refuse, i.e. today's behaviour), never the reverse.
- Extra `ps` fork on a contended lock only, plus one `ps` at lock creation on macOS.
- The tests that deliver signals into the swap window and after success use a quiet shim and a `BASH_ENV` `echo` function; if either hook point moves in install.sh the test fails on "marker never reached" rather than passing vacuously.
- No second copy of install.sh ships (reviewer checked: `MANIFEST.in` includes only the file itself); the implementer re-confirms with `git ls-files | grep install.sh`.
- install.sh is a leaf entry script (graph hubs not relevant); tests import helpers across `test_install_*` files, so helper names must not change.

## Code quality
Three tiny named helpers, no module-level mutable state beyond the existing `LOCK_HELD`; tests share helpers by import; all test files stay under 200 lines (new tests split by job into signals-window, identity and identity-env); one local fixture helper for the repeated reused-pid setup.
