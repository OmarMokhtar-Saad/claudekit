The plan passes review: 92/100, APPROVED, no critical or major issues. Every anchor I checked matches the repo.

**What I checked:**
- **`git_checks.py`:** the stale sentence is on lines 51-52 and `_CRED_SEPARATORS` is on line 53, as the plan says.
- **`git_state_victims.py`:** the line-19 residual comment and the `-d`-only return on lines 24-25 are there.
- **`git_state.py`:** the re-export blocks are on lines 20-48 and `any_only_on_branch` is on lines 83-84.
- **`git_state_refs.py`:** `only_on_branch` is on lines 128-132, with the `--exclude … --branches --remotes` form the plan reuses.
- **`concurrency-guard.py`:** `FIXES` (line 1447), `STATE_RULES` (1471), `_branch_probe` (1537), `_maybe_destructive` (1541), `_destroy_check` (1556), the dispatch (1792-1795) and `denial_message` (1907) are all where the plan says.
- **Test anchors:** no test refers to `FIXES` keys, `_branch_probe`, `_maybe_destructive` or `any_only_on_branch`, so the plan's claim that no `MUTANTS` anchor is touched holds.
- **Tests that flip:** `test_git_state_refs.py:82-84` and `test_git_state_refs_bypass.py:70` match the plan.
- **Docs:** `CONCURRENCY.md` has the rule row on line 83 and the residual on line 575.
- **`-m why` parsing:** `-m` already takes a value for `update-ref` (`git_state_args.py:21`), so `-m why` is parsed correctly.
- **Files list and steps:** they match in both directions, and the Tier, rollback, test strategy and agreed-rules sections are all present.

**What I couldn't check (no shell):** whether `rev-list --exclude` behaves as expected for `--remotes`, mypy on the hooks, and whether the new tests are actually red before the change. The plan's own red-first tests cover the first and last.

=== REVIEW ===
SCORE: 92
DECISION: APPROVED
CRITICAL_MAJOR_COUNT: 0
ISSUES:
- [MINOR] `branch_move_loses` / `only_on_remote_branch` run `rev-list` without a trailing `--`; a revision name that is also a file in cwd (e.g. a file named `main`) makes git fail with "ambiguous argument", which turns into a false `state-unreadable` deny — Location: Step 2a/2b, git_state_refs.py additions — Fix: append `"--"` after the `--remotes` argument in both new calls.
- [MINOR] `_ref_write_probe` lambda `(names and X) or Y` has type `Union[Sequence[str], bool]` against `Callable[[str], bool]`; mypy may reject it — Location: Step 2c, `_ref_write_probe` — Fix: use `(bool(names) and ...)` or a small inner function that returns bool.
- [MINOR] The C2 residual list leaves out `git push --prune <remote>` and `git push --mirror`, which delete remote branches with no `:X`/`--delete` spelling — Location: "Why C3 and C4 are text-only" residuals / `.ai/CONCURRENCY.md:575` — Fix: add both to the residuals written into CONCURRENCY.md.
- [MINOR] `git filter-repo` (separate tool, erases history and has no backup) is not named as a residual next to `filter-branch -f` — Location: Step 2 residuals — Fix: add one line to the CONCURRENCY.md residuals.
=== END REVIEW ===