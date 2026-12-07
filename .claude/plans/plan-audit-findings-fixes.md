# Plan: fix audit findings (git floor, install.sh signals + temp-file cleanup, fixture lint)

Tier: 3
Domain skills: none matched

## Status / next step

- Status: revision 2, after review round 1 (REVISE 77; panel 0 blocker / 5+ major). Not yet re-reviewed. Nothing edited yet.
- Next step: `/review` again, then owner approval, then `/implement` (Steps 1-4, one commit each).
- Step map: Step 1 git floor · Step 2 install.sh traps + temp cleanup · Step 3 signal tests · Step 4 fixture lint · Step 5 CHANGELOG (goes in the Step 2 commit and Step 1 commit, see Step 5).
- Decision taken in this revision: **`ruff format` of `src/` is dropped.** Evidence: `.github/workflows/ci.yml` and `.ai/CHECKLISTS.md` run only `ruff check`, and `pyproject.toml` has no format section, so 21 files are "unformatted" against a standard the project never adopted. Reformatting would also rewrite `security/command_validator.py` and `security/path_guard.py` for no behavioral gain. The owner can reopen it as a separate plan (config + CI gate + security files in their own commit).
- Out of scope, owner-gated: stale `.ai/BACKLOG.md` (v2.1.0 vs 3.2.1), security contact domain.

Files:
    `CONTRIBUTING.md`, `CHANGELOG.md`, `install.sh`,
    `tests/_worktree_fixtures.py`, `tests/test_worktree_reap.py`,
    `tests/test_worktree_manager.py`, `tests/test_worktree_containment.py`,
    `tests/test_worktree_archive.py`, `tests/test_worktree_concurrency.py`,
    `tests/test_install_signals.py`, `evals/fixtures/calc/tests/test_basic.py`

(`tests/test_install_signals.py` is a new file. The four `test_worktree_*` files besides `test_worktree_reap.py` are edited only if the Step 1 shim run shows failures in them.)

## Overview

Fixes audit findings 1-4 minus the unadopted formatter. Approach: small, separate commits. Riskiest step: Step 2 (trap semantics around the atomic swap), which is why Step 3 adds real signal tests.

## Implementation steps

1. **Git floor (finding 1).**
   - Source of the floor: `worktree-manager.py:486` calls `git merge-tree --write-tree`, documented as git >= 2.38 in `.claude/skills/using-git-worktrees/SKILL.md:246`. The manager's own minimum is `MIN_GIT=(2,17)`; 2.38 applies only to squash/merge detection.
   - Find the exact tests to mark by running them against a git that lacks the feature: create a scratch dir with a `git` wrapper that exits 129 when any argument is `merge-tree` and otherwise `exec`s the real git (same pattern as `fake_git("nomt", ...)` at `tests/test_worktree_reap.py:107`), then run `PATH=<scratch>:$PATH python3 -m pytest tests/test_worktree_*.py -q`. Mark exactly the tests that fail; tests that already pass under the shim (they assert "kept") stay unmarked. Based on reading the file, `test_H03_squash_merge_of_several_commits_is_detected` (line 41) is expected to be the one in `test_worktree_reap.py`; the run is authoritative.
   - `tests/_worktree_fixtures.py`: add
     ```python
     def _merge_tree_supported():
         with tempfile.TemporaryDirectory() as d:
             def g(*a):
                 return subprocess.run(["git", *a], cwd=d, capture_output=True, text=True)
             g("init", "-q")
             g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "--allow-empty", "-q", "-m", "x")
             return g("merge-tree", "--write-tree", "HEAD", "HEAD").returncode == 0
     requires_merge_tree = pytest.mark.skipif(not _merge_tree_supported(), reason="git >= 2.38 (merge-tree --write-tree)")
     ```
     The probe creates a commit first, so it cannot fail for lack of `HEAD`.
   - Guard against the probe wrongly skipping everywhere: add `test_probe_true_on_modern_git` that skips on old git but asserts `_merge_tree_supported()` is True when `git --version` >= 2.38 (parsed). It fails if the probe is broken on a modern git.
   - `CONTRIBUTING.md` Development Setup: add "git >= 2.38 is required for the worktree squash-detection tests; they skip on older git."
2. **install.sh signals and temp-file cleanup (findings 2 and 3).** Under `set -Eeuo pipefail` (line 4).
   - Replace the block at lines 138-143 with:
     ```bash
     _cleanup_temp_files() {
         rm -f "${CK_SKIP_FLAT:-}" "${CK_SKIP_JSON:-}" 2>/dev/null || true
         if [[ -n "${CK_KEEP_FLAT:-}" ]]; then
             rm -f "$CK_KEEP_FLAT" "${CK_KEEP_JSON:-}" "${CK_KEEP_REPORT:-}" "$CK_KEEP_FLAT.history" 2>/dev/null || true
         fi
     }
     _cleanup_on_failure() {
         [[ -d "$STAGING" ]] && rm -rf "$STAGING"
         _cleanup_temp_files
         print_err "Installation failed. Your existing .claude (if any) was left untouched."
     }
     trap '_cleanup_on_failure' ERR
     trap '_cleanup_on_failure; exit 130' INT
     trap '_cleanup_on_failure; exit 143' TERM
     ```
     The `.history` removal is guarded by `CK_KEEP_FLAT` being non-empty, so an early failure can never expand to a bare `.history` in the cwd, and every variable uses `${VAR:-}` for `set -u`. The explicit `exit` is required: a trap on INT/TERM does not stop the script by itself.
   - Swap window (lines 778-793): insert `trap '' INT TERM   # swap window: a signal here would delete staging after .claude moved to .bak` immediately before `if [[ -d "$FINAL_DEST" ]]; then` (line 779). Signals during the two `mv`s are ignored until line 802.
   - Line 802: replace `trap - ERR   # past the destructive phase; nothing left to clean up` with
     ```bash
     trap '_cleanup_temp_files' ERR   # past the swap: never touch the live .claude or print "left untouched"
     trap '_cleanup_temp_files; exit 130' INT
     trap '_cleanup_temp_files; exit 143' TERM
     ```
     After the swap `$STAGING` no longer exists, and these handlers never reference `$FINAL_DEST`, so the live `.claude` is untouched.
   - Line 1015 (`trap - ERR`, after the success path and the `rm -f` at ~931): change to `trap - ERR INT TERM`.
   - Not changed: lines 409, 468 and 667 call `_cleanup_on_failure` directly and keep working.
3. **Signal tests (new file `tests/test_install_signals.py`).** Each test runs `bash install.sh <tmp> --minimal --force` with `start_new_session=True`, `TMPDIR` set to a private tmp dir, and a PATH shim dir. Delivery is deterministic: a shim command touches a marker file then `sleep 30`; the test waits for the marker, then `os.killpg(proc.pid, sig)` (so the sleeping shim dies and bash runs its trap). Cases:
   - A `SIGINT` before the swap and B `SIGTERM` before the swap: a first normal install creates `<tmp>/.claude` with a sentinel file; the second run uses a `date` shim that blocks only when `$TMPDIR/ck-keep.*` already exists (the first `date` call after Step 740's temp file, line 780). Assert returncode 130 / 143, no `.claude.staging.*` in `<tmp>`, no `ck-skip.*` or `ck-keep.*` in `$TMPDIR`, sentinel still present in `.claude`.
   - C `SIGINT` after the swap: an `ls` shim that blocks when its arguments contain `.claude.bak-` (the retention scan, after line 802). Assert returncode 130, `<tmp>/.claude/agents` exists (the new install is live and untouched), no `ck-*` temp files in `$TMPDIR`.
   - The swap window itself (D) is not testable deterministically; it is covered by the `trap ''` line plus review.
   - Each test fails against current `install.sh` (staging / temp files left, or script continues after the signal), which is the regression proof.
4. **Fixture lint (finding 4a).** `ruff check --fix evals/fixtures/calc/tests/test_basic.py` (rules E401 and I001 x2, all auto-fixable). Confirm the fixture's own tests still pass: `python3 -m pytest evals/fixtures/calc/tests -q`.
5. **CHANGELOG.** `CHANGELOG.md` `[Unreleased]`: "install.sh now cleans its staging dir and temp files on Ctrl-C/kill and on late failures" goes in the Step 2 commit; "contributing: git >= 2.38 for worktree squash tests, which skip on older git" goes in the Step 1 commit.

## Agreed rules checked

Ran `ck decide match --path install.sh --text "install.sh trap cleanup"` via `PYTHONPATH=src` (the `ck` entry point is not installed here): no rule matched (empty output, exit 0). Hard rules checked by hand: no hook or settings edits; no counts edited; no new dependencies; bash 3.2 safe (`trap` with `''`, `exit` in handlers, no associative arrays). If a later ledger run returns a matched rule, the implementer stops and surfaces it.

## Validation commands

```bash
python3 -m pytest tests/ -q
python3 -m pytest tests/test_install_signals.py -q
PATH="$SCRATCH:$PATH" python3 -m pytest tests/test_worktree_*.py -q   # SCRATCH holds the merge-tree-failing git wrapper
ruff check src/ tests/ scripts/ .claude/operations/scripts/ evals/fixtures/calc/tests/
mypy
shellcheck install.sh .claude/hooks/*.sh
python3 scripts/gen-docs.py --check
python3 scripts/check-context-floor.py --check
```

## Rollback plan

One commit per step; `git revert <sha>` of the offending step. `install.sh` never touches the live `.claude` before the atomic swap, and Step 2 adds no code that removes `$FINAL_DEST`.

## Risk assessment

- Step 2 (medium): trap semantics differ between bash 3.2 and 5. Mitigated by tests A-C and shellcheck. Residual risk: a signal arriving between line 779 and 802 is ignored by design, so Ctrl-C is delayed by a few `mv`s.
- Step 1 (low): a wrong probe would skip tests everywhere. Mitigated by the probe-true-on-modern-git test.
- Step 3 (low): shims depend on `date`/`ls` call sites in `install.sh`; if those calls move, the tests fail loudly (the marker never appears and the test times out with a clear message).
- Step 4 (negligible): fixture only.
