# Plan: P1 Atomic writes (fleet-sync config writes, settings.json lock, write_atomic fsync)

Status: ready for review | Branch: ce/p1-atomic (from origin/main) | Next step: 1 (create atomic_io.py)
Steps: 1 helper (new file), 2 fleet-sync wiring, 3 adapt.write_atomic fsync, 4 tests, 5 docs/CHANGELOG, 6 gate run.

Tier: 3 (writes into other repositories' live config; ops engine + enforcement-adjacent src)

Files: .claude/operations/scripts/atomic_io.py, .claude/operations/scripts/fleet-sync.py, src/claudekit/adapt.py, tests/test_atomic_io.py, tests/test_fleet_sync_atomic.py, tests/test_adapt.py, CHANGELOG.md, .ai/CHANGELOG_AI.md

## Agreed rules checked
`ck decide match` (run by the main session; output in /Users/omarmokhtar/IdeaProjects/claudekit/.claude/plans/phase0-chaosengine-2026-12-13.txt lines 1-14): no active rule applies to this work. G-040 matched on keywords only and covers new projects, not this change; the plan still keeps its spirit (stateless helper module, one lock/atomic helper reused by all writes, small files). G-036 applies to implement-time ordering only. G-041/G-042/G-034 not touched. No active rule is contradicted.

## Phase 0: Design precheck
Ownership model: fleet-sync is the only writer here, but it writes into files other tools also write (a project's `.claude/settings.json` is edited by `install.sh`/`install_overrides.py settings`, `ck`, and by the operator's editor), so the read-modify-write on settings.json must be serialised against concurrent fleet-sync runs and made crash-safe, not made exclusive against every writer. The value is carried by exactly four bare `open(...,"w")` calls in `fleet-sync.py` (`:233` settings.json, `:301` code-reviewer.md, `:385` skills-registry.json, `:489` report) plus `adapt.write_atomic` (`src/claudekit/adapt.py:286-310`), which the CLI and skill_fit/skill_roles already route through; the model covers all of them. Prior searches (rejections and knowledge ledger) were run by the main session (same phase0 file): the hits are keyword overlap only. The one relevant prior is the e2e-lane-a lock-coverage note: a lock that is never contended in tests proves nothing, so the lock path is tested with real contending processes (step 4 helper test 6 and fleet test 2) plus a no-lock control.

Already done on origin/main? No: `grep -n 'open(' fleet-sync.py` still shows the bare writes, `write_atomic` has no fsync, and `atomic_io` exists nowhere in the repo.

## Overview
Make every fleet-sync config write atomic (same-dir temp file, fsync file, `os.replace`, fsync directory), serialise the settings.json (and registry) read-modify-write with a stdlib `fcntl.flock`, and add the missing fsyncs to `adapt.write_atomic`.

## Scope / non-goals
- In: the four fleet-sync writes; `adapt.write_atomic` fsync; tests; CHANGELOG.
- Out: `shutil.copytree`/`rmtree` of skill directories in fleet-sync (not config files, not single-file atomic); `install.sh` and `install_overrides.py` writers; `team.py`/`worktree-manager.py`/`review-panel.py` which each have their own `os.replace` without fsync (list as a follow-up, do not widen this plan). Windows (`fcntl` absent): helper degrades to no lock with a documented comment; the kit targets macOS/Linux.

## Key decision: how fleet-sync gets the helper
Options: (a) `from claudekit.adapt import write_atomic`; (b) a new stdlib-only sibling module in `.claude/operations/scripts/`; (c) inline copy in fleet-sync.py.
Chosen: **(b) `atomic_io.py`**. Evidence: ops scripts must stay stdlib-only and run as plain `python3 script.py` from the kit checkout with no install (`install.sh:267` copies `operations/scripts/*.py`; fleet-sync hardcodes `KIT=~/IdeaProjects/claudekit`, and `src/` is not on its `sys.path`), so (a) would fail on any machine without `pip install claudekit-agents`. Sibling helper imports already exist: `project-graph.py:57` does `sys.path.insert(0, dirname(__file__))`; `install_overrides.py` is a sibling module imported by `install.sh:868`. The wheel cannot import from `.claude/operations`, so `adapt.write_atomic` keeps its own copy of the fsync logic (step 3); a test asserts both implementations meet the same contract (fsync order), so drift is caught. Cost: ~25 duplicated lines, accepted. (c) rejected: lock + atomic + mode-carry would be copied into an already 497-line file. Owner may veto (b) in favour of (c); nothing else changes.

Lock-file placement: a lock file next to settings.json would leave an untracked file in every kitted repo (fleet-sync's contract is "downstream left UNCOMMITTED, minimal"), and locking the target itself is wrong because `os.replace` swaps the inode. So the lock file lives in `tempfile.gettempdir()` named `ck-lock-<sha256(realpath target)[:16]>`; it is never deleted (deleting a lock file races), it is tiny and in the OS temp dir.

## Implementation steps

### Step 0 (implementer pre-step): scripts-directory enumeration check
Before creating the file, grep tests and gates for anything that enumerates `operations/scripts` files: at least `tests/test_skill_fit.py:159`, `tests/test_gate_scope.py:58` and `python3 scripts/gen-docs.py --check` (plus `rg -n "operations/scripts" tests scripts`). Create `atomic_io.py` (step 1) and re-run those; if any is tripped by the new file (counts, allowlists, naming rules), adjust that test/generator input in the same change and ADD that path to `Files:` before editing it (plan-gate binds edits to the approved list, so this means amending the plan and re-approval, not a silent edit). Counts are never hand-edited (hard rule 8). Done when: the three checks are green with `atomic_io.py` present or the needed adjustment is listed in `Files:`.

### Step 1: create `.claude/operations/scripts/atomic_io.py` (~60 lines, stdlib only)
- `atomic_write_text(path, text, encoding="utf-8")`: `path = os.path.realpath(path)` (so a symlinked settings.json is updated in place, not replaced by a regular file); `tempfile.NamedTemporaryFile("w", dir=parent, prefix=name+".", suffix=".tmp", delete=False)`; write, `flush()`, `os.fsync(fileno)`; copy existing mode with `os.chmod(tmp, st_mode & 0o7777)` when the target exists (mirrors `adapt.py:301-309`); `os.replace(tmp, path)`; then `_fsync_dir(parent)`; on any `BaseException` before replace completes, unlink tmp and re-raise.
- `_fsync_dir(d)`: `fd = os.open(d, os.O_RDONLY)`; `os.fsync(fd)`; close in `finally`; swallow `OSError` only on the `os.open`/`fsync` of a directory (some filesystems refuse), never on the file fsync.
- `file_lock(target, timeout=5.0)`: contextmanager; the lock file is opened with `fd = os.open(lockpath, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)` (never truncated, never `open(..., "w")`; O_NOFOLLOW because the temp dir is shared and a planted symlink must not redirect us), then `fcntl.flock(fd, LOCK_EX | LOCK_NB)` polling every 0.05 s as in `team.py:115-133` (pattern only, not imported). Any `OSError` from the open (`PermissionError` when another user owns the file, `ELOOP` on a symlink) or the flock is normalised to `TimeoutError("lock busy")` semantics: the caller treats it as "lock busy, skipped" and writes nothing. Expiry also raises `TimeoutError`. Unlock and close in `finally`. `fcntl` imported inside `try/except ImportError` -> no-op lock.
- `locked_update(path, fn, timeout=5.0)`: under `file_lock(path, timeout)`, read text (or None if absent), `new = fn(text)`; if `new is not None and new != text`, `atomic_write_text`. Returns True when written. `timeout` is passed straight through to `file_lock`. This is the one helper for read-modify-write.
- Done when: `python3 -c "import atomic_io"` works from the scripts dir; `ruff check` and `mypy` clean (~15 min).

### Step 2: wire `fleet-sync.py` (4 writes)
Add after the stdlib imports (`fleet-sync.py:14-22`): `sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))` then `import atomic_io` (needed because tests load the script with `spec_from_file_location`, so `sys.path[0]` is not the scripts dir).
- `:233` in `carry_autocompact_window` (current: `with open(path, "w", encoding="utf-8") as fh: fh.write(new_text)`): restructure so the read at `:209` through the write is one `locked_update(path, fn)` when `not dry`. The pure-compute part (lines `:210-231`: JSON parse, key-present skips, textual insertion, validation) moves into the `fn` closure, which records its `(log_key, line)` outcome in a local list; return values and message strings stay byte-identical (existing `tests/test_fleet_sync_autocompact.py` pins them). `dry=True` runs the same compute without lock or write. Catch `(TimeoutError, OSError)` (TimeoutError is an OSError subclass, but both are named so the intent is explicit; this covers lock busy, a foreign-owned lock file and an ELOOP symlink) and return `("skipped", "settings.json: lock busy -- left alone")`.
- `:301` code-reviewer.md: the body is read at `:280` outside any lock, so wrap `:280-303` in `with atomic_io.file_lock(A):` (only when `not dry`; a plain context manager, NOT a `locked_update` closure, because that block has many skip-log branches that append to `L`) and replace the bare open with `atomic_io.atomic_write_text(A, body.replace(...))`. A lock `OSError`/`TimeoutError` appends a "code-reviewer.md: lock busy -- left alone" line to `L["skipped"]`.
- `:385` skills-registry.json: wrap the read at `:346` through the write `:385-387` in `with atomic_io.file_lock(R):` when `not dry`; the write becomes `atomic_io.atomic_write_text(R, json.dumps(reg, indent=2) + "\n")` (same bytes as `json.dump` + `"\n"`). A `TimeoutError`/`OSError` from the lock falls into the existing `except Exception` at `:391` and is logged as skipped.
- `:489` report: `atomic_io.atomic_write_text(args.report, "\n".join(lines))` (after the `os.makedirs` at `:488`; no lock, the report is single-writer).
- Done when: `grep -n 'open(.*"w"' .claude/operations/scripts/fleet-sync.py` returns nothing and `pytest tests/test_fleet_sync_autocompact.py tests/test_fleet_skill_phase_a.py tests/test_skills_profile_preserved.py tests/test_008_batch2_merges.py -q` is green (~25 min).

### Step 3: `src/claudekit/adapt.py` `write_atomic` (`:286-316`)
- Inside the `with handle:` block (`:299-300`) after `handle.write(text)` add `handle.flush()` and `os.fsync(handle.fileno())`.
- After `os.replace(str(tmp), str(path))` (`:310`) add a directory fsync (`os.open(parent, os.O_RDONLY)`, `os.fsync`, close; `OSError` on the directory open/fsync swallowed, nothing else). Keep the existing `except BaseException` cleanup and the docstring updated to say "fsync file, replace, fsync directory".
- Behaviour otherwise unchanged (mode carry, no-residue contract at `tests/test_adapt.py:186-201`). Do NOT add realpath here (changes semantics for symlinked targets across `ck adapt`; note as follow-up).
- Done when: `pytest tests/test_adapt.py tests/test_skill_fit*.py -q` green (~10 min).

### Step 4: tests (behavioural; subprocess kill and real threads/processes, no mocks of the logic under test)
`tests/test_atomic_io.py` (helper contract, ~120 lines; loads `atomic_io` by path):
1. `test_fsync_file_then_replace_then_fsync_dir`: wrap `os.fsync` and `os.replace` with recorders (monkeypatch on the module's `os`), write, assert order `fsync(file) < replace < fsync(dir)` and that a fsync was issued for a directory fd (`stat.S_ISDIR(os.fstat(fd).st_mode)` captured at call time).
2. `test_kill_mid_write_leaves_old_file_intact`: spawn `python3 -I` child that imports atomic_io and patches `atomic_io.os.replace` to `os.kill(os.getpid(), signal.SIGKILL)`; target holds `{"old": 1}`; assert child returncode `== -9`, target bytes unchanged and `json.loads` OK. Second run of the helper (no patch) must succeed afterwards, proving a leftover `.tmp` blocks nothing. Also a second child killed during the temp write (patch `os.fsync` to SIGKILL): target still intact.
3. `test_failed_replace_cleans_tmp`: `os.replace` raises `OSError`; target intact, no `*.tmp` residue.
4. `test_mode_carried_and_symlink_target_updated_in_place`: 0644 target keeps 0644; a symlink `settings.json -> real.json` stays a symlink and `real.json` has the new content.
5. `test_lock_timeout`: hold `file_lock(p)` in the parent, a child with `timeout=0.3` raises `TimeoutError` (assert via exit code/stderr).
6. `test_concurrent_locked_update_loses_no_keys`: 8 `subprocess` children (not threads: `flock` is per open-file-description, so threads sharing one fd would mislead; children are real) each `locked_update(path, fn, timeout=30)` adding key k_i with a `time.sleep(0.2)` inside fn to widen the race; assert all 8 keys present. Control test `test_race_without_lock_loses_keys_control` runs the same children with the same sleep between read and write using `atomic_write_text` but no `file_lock` and asserts `len(keys) < 8`. The sleep must be large (0.2 s, far above process start-up jitter) so the children's read windows overlap deterministically; children are started together behind a shared start barrier file/event, and the control asserts at least one lost key over up to 3 attempts so a rare serial interleaving cannot flake the suite. Add test 6b `test_lock_file_open_is_nofollow_and_never_truncated`: pre-create the lock path as a symlink -> `file_lock` raises `OSError`/`TimeoutError`, and a lock file with content keeps its bytes after use.

`tests/test_fleet_sync_atomic.py` (fleet-sync integration, ~90 lines; reuse the `load()`/`project()` pattern from `tests/test_fleet_sync_autocompact.py:21-42`, do not import it):
1. `test_carry_autocompact_never_leaves_half_written_settings`: a subprocess runs `fs.carry_autocompact_window` with `atomic_io.os.replace` patched to SIGKILL; settings.json is byte-identical to before and still valid JSON.
2. `test_concurrent_settings_merge_keeps_every_key`: N children, half call `carry_autocompact_window`, half run `atomic_io.locked_update` adding other top-level keys; final file is valid JSON containing `autoCompactWindow` and every added key. Run 3x to catch races. Docstring states plainly: this proves fleet-sync serialises with ITSELF (and any writer that uses `atomic_io`) only; the real `install_overrides.py settings` takes no lock, so closing that gap is an owner-gated follow-up, not covered here.
3. `test_dry_run_takes_no_lock_and_writes_nothing`: with the lock held by the parent, `dry=True` returns immediately and does not touch the file; `dry=False` returns `("skipped", "...lock busy...")`. The short wait is injected through the `timeout=` parameter of `locked_update` (`carry_autocompact_window` reads it from a module constant `LOCK_TIMEOUT` in fleet-sync that the test patches to 0.2; no `time.sleep` patching). Also a case where the lock file is a foreign symlink: result is `("skipped", ...lock busy...)`, never an exception.
4. `test_registry_and_report_and_reviewer_writes_are_atomic`: source-level behavioural guard: run the fleet-sync functions against a tmp project where `os.replace` is patched to fail; assert the originals are untouched. (The report write is exercised through `main()` with `--report` in tmp and `KIT`/`ROOT` patched, reusing the approach in `tests/test_fleet_skill_phase_a.py`; implementer reads that file for its harness first.)
5. `test_no_bare_write_opens_remain`: regex over `fleet-sync.py` for `open\([^)]*["']w["']` returns no match (cheap regression pin; the behavioural tests above are the real proof).

`tests/test_adapt.py`: add `TestAtomicWrite.test_fsyncs_file_then_directory` (same recorder as helper test 1, against `adapt.write_atomic`) and `test_failed_fsync_leaves_original_and_no_residue` (patch `adapt.os.fsync` to raise `OSError`; the original survives, no `.tmp`). A cross-contract test in `test_atomic_io.py` asserts `adapt.write_atomic` and `atomic_io.atomic_write_text` produce the same recorded syscall order, so the two copies cannot drift.

Done when: all new tests green locally 3 times in a row (concurrency) (~40 min).

### Step 5: docs
- `CHANGELOG.md` under `## [Unreleased]` (line 13), new `### Atomic fleet writes` section, top of the list: "`fleet-sync.py` writes settings.json, `code-reviewer.md`, `skills-registry.json` and its report atomically (same-dir temp, fsync, `os.replace`, directory fsync); the settings.json and registry read-modify-write holds a `flock`, so concurrent fleet-sync runs no longer lose keys and an interrupted run no longer truncates a project's live config. `adapt.write_atomic` now fsyncs the file and its directory. New stdlib-only `operations/scripts/atomic_io.py`."
- `.ai/CHANGELOG_AI.md`: one entry at top (`## 2026-12-13 -- atomic writes (branch ce/p1-atomic)`): why a sibling helper not an `adapt` import; lock file location; out-of-scope writers listed in Scope.
- Done when: entry present (~5 min).

### Step 6: gates (implementer runs; failing ones block commit)
See Validation. Commit: `feat(fleet-sync): atomic config writes with fsync and settings lock`, one concern, with the `Co-Authored-By:` line.

## Testing strategy
Behavioural per CLAUDE.md: real child processes killed with SIGKILL at the `os.replace`/`os.fsync` seams (a described interruption is not proof), real concurrent processes against one file, and a no-lock control showing the race is real. The existing fleet-sync tests are the byte-for-byte regression net for return strings and insertion formatting. No test touches the real `~/IdeaProjects`; all use `tmp_path`. `ECC_HOOK_PROFILE` is irrelevant (no hook involved) but children are launched with `-I` and an explicit env.

## Validation commands
```
python3 -m pytest tests/test_atomic_io.py tests/test_fleet_sync_atomic.py tests/test_adapt.py tests/test_fleet_sync_autocompact.py tests/test_fleet_skill_phase_a.py tests/test_skills_profile_preserved.py tests/test_008_batch2_merges.py -q
python3 -m pytest tests/ -q
ruff check src/ tests/ scripts/ .claude/operations/scripts/
mypy
python3 scripts/gen-docs.py --check
python3 scripts/gen-registry.py --check
python3 scripts/check-context-floor.py --check
shellcheck install.sh .claude/hooks/*.sh
```
`gen-docs --check`/`gen-registry --check` must be confirmed to ignore an extra ops script (grep of `scripts/gen-docs.py` for `operations/scripts` found no counting of it, but run the check; if it flags `atomic_io.py`, that is a finding for the owner, never a hand edit of counts).

## Rollback
All changes are in one branch/commit: `git revert <sha>` (or drop the branch before merge). Runtime rollback needs nothing: no schema, no persistent state; the only residue is tiny `ck-lock-*` files in the OS temp dir, harmless. The new helper is purely additive; reverting fleet-sync alone restores the bare writes.

## Risk assessment
- LOW-MEDIUM: `carry_autocompact_window` restructure could change its messages; mitigated by the existing exact-text tests (step 2 Done-when).
- `atomic_io` is a new importable name on `sys.path[0]` of fleet-sync; the generic name could shadow a user module only for that one script run; accepted (same as `install_overrides`).
- Lock on exotic filesystems (NFS) may not serialise; the temp-dir lock location is local, so it serialises same-machine runs, which is the real case. Cross-machine concurrent runs are out of scope.
- Dir fsync on macOS does not force a media flush (needs `F_FULLFSYNC`); we claim crash-consistency of replace ordering, not power-loss durability on APFS. Stated honestly in the docstring; `fcntl.F_FULLFSYNC` is an optional follow-up.
- A killed process leaves a `*.tmp` sibling in `<project>/.claude/`; unavoidable and not cleaned (cleanup racing a live writer is worse). Follow-up: sweep `*.tmp` older than a day in `ck doctor`.
- Shared temp dir lock file: another local user could pre-create or symlink `ck-lock-*`; mitigated by `O_NOFOLLOW`, mode 0600, no truncation, and treating any open/flock `OSError` as "lock busy, skipped" (a denial of service on one fleet-sync step at worst, never a write through the symlink).
- UNVERIFIED: `gen-docs --check` behaviour with a new ops script (step 0 resolves it); harness details of `tests/test_fleet_skill_phase_a.py` for the `main()` report test.
- Blast radius: `adapt.write_atomic` has 8 call sites (`cli/main.py:1841,1881`, `skill_fit.py:393,643,846`, `skill_roles.py:242,261`); the change only adds fsyncs, so the failure mode is slower writes, not changed content.
- Owner-gated decisions: (1) sibling helper (b) vs inline (c); (2) whether to extend the lock to `install_overrides.py settings` (the actual concurrent writer in practice), left out here.

## Code quality
Stateless module, no module-level mutable state; one helper (`locked_update`) for every locked read-modify-write; `atomic_io.py` and each test file stay well under 300/200 lines; ruff line length 100; py3.9-compatible typing (`Optional`, no `X | Y`).
