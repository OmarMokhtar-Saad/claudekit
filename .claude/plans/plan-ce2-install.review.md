The plan is approved at 92/100 with no critical or major issues. These checks were by reading only. I couldn't run anything, so the bash signal behaviour and the mutation tests are unproven.

**Checked against the repo, all matched:**
- **`install.sh` lines:** the traps at 154-157, `_pid_alive` at 178-181, `_refuse_lock` with `${1:-unknown}` at 187, and the `echo "$$" > pid` writes at 194 and 248. Also the condition at 205, the `_refuse_lock "$pid"` calls at 214 and 217 (226 and 232 left alone), the window traps at 902/905/913, the post-swap traps at 928-929, the reset at 1149 and the "Start using ClaudeKit" line at 1199.
- **`docs/cli.md:31-33`:** the manual `rm -rf` recovery text is there.
- **Test helpers:** every helper the plan names exists, and `kill_group` uses SIGKILL, which the reused-pid setup needs.
- **Plan structure:** every step's file is in `Files:` and no listed file is unused. The plan has Tier, Agreed rules, Rollback and Testing sections, and no domain-skills trigger file exists.

**Logic:**
- **Fail-safe takeover:** the existing re-check at 234-239 still guards the new identity check. If the lock is replaced between reading the pid and reading `start`, the install still refuses.
- **Older locks:** a lock with no `start` file, or one recorded with a different kind of start time, is refused as it is today.

=== REVIEW ===
SCORE: 92
DECISION: APPROVED
CRITICAL_MAJOR_COUNT: 0
ISSUES:
- [MINOR] Test 8 calls `make_blocking_env(tmp_path / "second")`, but `make_blocking_env` (tests/test_install_lock.py:35) and `_env` (tests/test_install_signals.py:52) call `mkdir(exist_ok=True)` without `parents=True`, so it raises FileNotFoundError unless `second/` exists first — Location: plan Step 4, test 8 — Fix: create `(tmp_path / "second").mkdir()` before the call.
- [MINOR] `_write_lock_record` runs outside any condition under `set -eE`. A failing `ps`/`cat` inside `$(...)` in an assignment would fire the ERR trap and errexit, contradicting "A failed `ps` writes an empty `start`, harmless" — Location: Step 3 `_proc_start` / `_write_lock_record` — Fix: state explicitly `if out=$(...); then ... fi` or `|| true` on every substitution, and add a test with the failing `ps` shim on the lock-creation path (macOS).
- [MINOR] The `BASH_ENV` `echo` function in the after-success test sends SIGQUIT to a `sleep 30` that is not a shim, so `ulimit -c 0` does not cover it and a core file can be written — Location: Step 4 test_install_signals_window.py — Fix: put `ulimit -c 0` in the BASH_ENV file.
- [MINOR] Test 10 and mutant (f) are Linux-only, and Prerequisites say tests run on the Pro (macOS), so the `/proc` comm-parsing guard is never run red locally — Location: Step 4 test 10 / red check — Fix: record that mutant (f) is verified on Linux CI (or a Linux container), or say it is unverified in the PR body.
- [MINOR] The import sources are not stated: `run_install`/`make_blocking_env`/`start_blocked`/`wait_for`/`kill_group` live in test_install_lock.py, while `make_lock`/`dead_pid` live in test_install_lock_stale.py — Location: Step 4 test_install_lock_identity.py header — Fix: name the modules.
- [MINOR] The QUIT-skips-EXIT-trap and HUP-runs-EXIT-trap claims (Step 1.4) rest on bash internals and are unverified by this review. The HUP rc is left open ("129 or -SIGHUP") — Location: Step 1.4 / Step 4 after-success test — Fix: implementer records the observed rc for bash 3.2 and 5.x in the PR body, as the plan already says.
=== END REVIEW ===