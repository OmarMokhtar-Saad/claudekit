# Plan: fix audit findings (git floor, install.sh signals + temp-file cleanup, fixture lint)

Tier: 3
Domain skills: none matched

## Status / next step

- Status: revision 3 (review history lives in `.claude/plans/*.review.md`, not here). Nothing edited yet.
- Next step: `/review`, then owner approval, then `/implement`.
- Step map: Step 1 git floor + its CHANGELOG line · Step 2 install.sh traps + its CHANGELOG line · Step 3 signal tests · Step 4 fixture lint. Four commits, one per step.
- Decision: **`ruff format` of `src/` is dropped.** CI (`.github/workflows/ci.yml`) and `.ai/CHECKLISTS.md` run only `ruff check`; `pyproject.toml` has no format section; reformatting would rewrite `security/command_validator.py` and `path_guard.py` for no behavioral gain. Reopen as a separate plan if wanted.
- Out of scope, owner-gated: stale `.ai/BACKLOG.md`, security contact domain.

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
   - Source: `worktree-manager.py:486` calls `git merge-tree --write-tree` (git >= 2.38, documented at `.claude/skills/using-git-worktrees/SKILL.md:246`). The manager's own minimum stays `MIN_GIT=(2,17)`.
   - Measure first, do not guess. The implementer writes `$SCRATCH/mkshim.py` with the Write tool (no shell `exec`/`chmod` text in Bash commands; the command-guard blocks them). It creates `$SCRATCH/bin/git`, a bash script that exits 129 when any argument is `merge-tree` and otherwise runs the real git by absolute path (`/usr/bin/git "$@"`, no `exec`), and sets the exec bit with `os.chmod`. Then run `python3 $SCRATCH/mkshim.py && PATH="$SCRATCH/bin:$PATH" python3 -m pytest tests/test_worktree_*.py -q` and mark exactly the tests that fail. Tests that pass under the shim (they assert "kept") stay unmarked. `test_H03_squash_merge_of_several_commits_is_detected` (`tests/test_worktree_reap.py:41`) is expected; the run is authoritative. The four other `test_worktree_*` files are edited only if the run shows failures there.
   - `tests/_worktree_fixtures.py`: add `import re` and `import tempfile`, then
     ```python
     def _git_version():
         out = subprocess.run(["git", "--version"], capture_output=True, text=True).stdout
         m = re.search(r"(\d+)\.(\d+)", out)
         return (int(m.group(1)), int(m.group(2))) if m else (0, 0)

     def _merge_tree_supported():
         env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
         with tempfile.TemporaryDirectory() as d:
             def g(*a):
                 return subprocess.run(["git", *a], cwd=d, env=env, capture_output=True, text=True)
             g("init", "-q")
             g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "--allow-empty", "-q", "-m", "x")
             return g("merge-tree", "--write-tree", "HEAD", "HEAD").returncode == 0

     requires_merge_tree = pytest.mark.skipif(
         not _merge_tree_supported(), reason="git >= 2.38 (merge-tree --write-tree)")
     ```
     The probe makes a commit first, so it cannot fail for lack of `HEAD`, and ignores the user's git config.
   - Probe guard, in `tests/test_worktree_reap.py`: `test_probe_true_on_modern_git` asserts `_merge_tree_supported()` is True when `_git_version() >= (2, 38)` (skips below). A broken probe on modern git fails it instead of silently skipping everything.
   - `CONTRIBUTING.md`, Development Setup code block (after `pip install -r tests/requirements.txt`): a sentence "git >= 2.38 is required for the worktree squash-detection tests; they skip on older git."
   - `CHANGELOG.md` `[Unreleased]`: one line for the git floor, in this commit.
2. **install.sh signals and temp-file cleanup (findings 2 and 3).** The script runs under `set -Eeuo pipefail` (line 4).
   - Replace lines 138-143 with:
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
     `${VAR:-}` everywhere for `set -u`; the `.history` removal is guarded by a non-empty `CK_KEEP_FLAT`, so an early failure never expands to a bare `.history`. The explicit `exit` is required: a trap on INT/TERM does not stop the script.
   - Swap window: insert `trap '' INT TERM   # swap window: a signal here would delete staging after .claude moved to .bak` on the line **after** the `BACKUP=...$(date ...)` line (current line 780), i.e. before `mv "$FINAL_DEST" "$BACKUP"`. The `date` substitution therefore runs with the normal handlers. Ignored signals are restored at line 802.
   - Line 802: replace `trap - ERR   # past the destructive phase; nothing left to clean up` with
     ```bash
     trap - ERR   # past the destructive phase: never touch the live .claude or print "left untouched"
     trap '_cleanup_temp_files; echo "Interrupted after the swap: the new .claude is live; previous copy kept in .claude.bak-*" >&2; exit 130' INT
     trap '_cleanup_temp_files; echo "Terminated after the swap: the new .claude is live; previous copy kept in .claude.bak-*" >&2; exit 143' TERM
     ```
     The post-swap ERR trap stays cleared on purpose: `$CK_SKIP_JSON` (line 896) and `$CK_KEEP_JSON` (line 875) are read by the manifest step, and a spurious ERR from a `$(...)` at lines 834/839 must not delete them early. The success path still removes the files at ~931, as today.
   - Line ~1015 (`trap - ERR`, after the success path): change to `trap - ERR INT TERM`.
   - Not changed: lines 409, 468 and 667 call `_cleanup_on_failure` directly and keep working.
   - `CHANGELOG.md` `[Unreleased]`: one line for the install cleanup, in this commit.
   - Alternatives considered: a single EXIT trap with a success flag (rejected: also fires on the success path and on the `exit 0` cancel at line 153, widening the blast radius); temp files inside `$STAGING` (rejected: the python helpers and the `mktemp` contract use `$TMPDIR` and the paths are exported); a flag-based non-fatal `mv` (rejected: more code, no gain over ignoring signals for two `mv`s).
   - Known limitations: if SIGINT is already ignored by the parent (a `&` background job), `trap ... INT` is a no-op (bash cannot trap a signal ignored at entry); the ignore window delays Ctrl-C during the swap by a few `mv`s; SIGKILL cannot be handled.
3. **Signal tests (new file `tests/test_install_signals.py`).**
   - Harness: run `bash install.sh <tmp> --minimal` with `start_new_session=True`, a private `TMPDIR` (a `tmp_path` subdir), and a shim dir first on `PATH`. A shim touches a marker file, then `sleep 30`. The test polls for the marker (timeout 30 s, then fails with "shim never reached: install.sh call site moved"), then `os.killpg(proc.pid, sig)`, then `proc.wait(timeout=20)`. A `finally` block does `os.killpg(proc.pid, SIGKILL)` and `proc.wait()` so a failure never leaves processes. Shims are written by the test with `Path.write_text` and `os.chmod` (Python, not a shell command), delegate to the real binary by the absolute path resolved with `shutil.which` before PATH is changed, and call it as `"$REAL" "$@"`.
   - A and B (pre-swap, SIGINT and SIGTERM): first run a plain `bash install.sh <tmp> --minimal --force`, add a sentinel file in `<tmp>/.claude`, then run the second install **with `--yes` and without `--force`** (the reconcile block at lines 747-776 only runs then). The `git` shim blocks when its arguments contain `rev-parse` and `--git-dir` (line 748, after `ck-keep.*` exists at line 740), otherwise passes through. This proves the INT/TERM handler, not the ERR path. Assert: returncode 130 / 143; output contains "Installation failed"; no `.claude.staging.*` in `<tmp>`; no `ck-skip.*` or `ck-keep.*` in `$TMPDIR`; the sentinel still exists in `<tmp>/.claude`.
   - C (post-swap SIGINT): same two-run setup. The `ls` shim blocks when its arguments contain `.claude.bak-` (backup retention scan, line 814, after the swap and the line-802 trap change), otherwise passes through to the real `ls`. Assert: returncode 130; `<tmp>/.claude/agents` exists (new install live); one `.claude.bak-*` exists; no `ck-*` files in `$TMPDIR`; output mentions "Interrupted after the swap" and does **not** contain "left untouched".
   - The swap window (two `mv`s) is not deterministically testable; it is covered by the `trap ''` line and review.
   - Regression proof: A, B and C fail against the current `install.sh` (staging or temp files left behind; the script keeps running after the signal).
4. **Fixture lint (finding 4a).** `ruff check --fix evals/fixtures/calc/tests/test_basic.py` (E401, I001 x2). Then `python3 -m pytest evals/fixtures/calc/tests -q`.

## Agreed rules checked

Ran `ck decide match --path install.sh --text "install.sh trap cleanup"` via `PYTHONPATH=src` (the `ck` entry point is not installed here): no rule matched (empty output, exit 0). Hard rules checked by hand: no hook or settings edits; no counts edited; no new dependencies; bash 3.2 safe (`trap` with `''`, `exit` in handlers, no associative arrays). If a later ledger run returns a matched rule, the implementer stops and surfaces it.

## Validation commands

```bash
python3 -m pytest tests/ -q
python3 -m pytest tests/test_install_signals.py -q
python3 "$SCRATCH/mkshim.py" && PATH="$SCRATCH/bin:$PATH" python3 -m pytest tests/test_worktree_*.py -q   # old-git simulation
ruff check src/ tests/ scripts/ .claude/operations/scripts/ evals/fixtures/calc/tests/
mypy
shellcheck install.sh .claude/hooks/*.sh
python3 scripts/gen-docs.py --check
python3 scripts/check-context-floor.py --check
```

## Rollback plan

One commit per step; `git revert <sha>` of the offending step. `install.sh` never touches the live `.claude` before the atomic swap, and Step 2 adds no code that removes `$FINAL_DEST`.

## Risk assessment

- Step 2 (medium): trap semantics differ between bash 3.2 and 5. Mitigated by tests A-C and shellcheck. Residual risk: a signal between the swap-window `trap ''` and line 802 is ignored by design (Ctrl-C delayed by a few `mv`s).
- Step 1 (low): a wrong probe would skip tests everywhere. Mitigated by the probe-true-on-modern-git test.
- Step 3 (low): shims depend on the `git rev-parse --git-dir` and `ls .claude.bak-*` call sites in `install.sh`; if those calls move, the tests fail loudly (the marker never appears and the test times out with a clear message).
- Step 4 (negligible): fixture only.
