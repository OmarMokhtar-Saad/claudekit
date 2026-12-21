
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
