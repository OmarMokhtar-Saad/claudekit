Permission deny rule (../../.claude-acct-personal2/settings.json): Bash(git push * main:*) mixes * with the trailing :* prefix syntax, so it is matched as a literal prefix (the * is not expanded) and will likely never match. Use Bash(git push * main*) for wildcard matching.
[Major] `plan-ce2-install.md` Step 4, `test_signal_after_success_releases_lock[HUP]` (Step 1 item 4). If `HUP` is left out of `trap - ERR INT TERM HUP` at install.sh:1149, the test still passes. The post-swap HUP handler from item 3 stays armed, exits 129 and releases the lock, and the test checks only rc and on-disk state. A successful install would then report "Interrupted after the swap" on a late hangup without any test catching it. Fix: also assert `"Interrupted after the swap" not in out`, and add this mutant to the red check.

[Nit] Step 4 red check (f) and test 10. Test 10 is skipped without `/proc`, so the naive `$22` mutant cannot go red on the Pro. Say where it runs (a Linux box or a throwaway CI push), or don't record it as verified.

[Nit] Overview D-D8. "bash skips the EXIT trap on SIGQUIT … (rc -3)" comes from reading only, and non-interactive bash may treat SIGQUIT specially. Run the new QUIT case against the unmodified install.sh under bash 3.2 and 5.x and record the rc. Do this before the changelog states that the lock "leaked on SIGQUIT".

[Nit] Test 1 and 2, "dead pid not in output". The refusal message includes the tmp project path, whose digits can contain the pid. Assert `"(pid %d)" % dead not in out` instead.

[Nit] Step 5, `docs/cli.md`. Manual `rm -rf` is not only for older-installer locks. It also remains when identity can't be proven (same-second reuse on macOS, `ps` unavailable, different record kinds). Word it that way.

The `ck decide match` result in "Agreed rules checked" was not re-run, because I have no shell. None of the injected rules I saw is contradicted by the plan.

PANEL: 0 blocker, 1 major
