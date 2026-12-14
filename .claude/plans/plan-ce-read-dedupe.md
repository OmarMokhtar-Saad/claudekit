# Plan: ce-read-dedupe (Q6, audit 2026-12-14 row B9) - hint on the 3rd overlapping Read

Status: ready for review (revision 1: reviewer REVISE 84 addressed)
Tier: 2 (one new advisory hook + tests; nothing under `src/claudekit/security/`, no schema surface)
Branch/worktree: `ce/read-dedupe` at `/Users/omarmokhtar/IdeaProjects/claudekit-ce-read-dedupe`
Verdict: BUILD (narrow). Ships UNWIRED; owner wires it (settings.json is owner-only).

Files: .claude/hooks/read-dedupe.py, tests/read_dedupe_helpers.py, tests/test_read_dedupe.py, tests/test_read_dedupe_mutants.py, tests/test_structure.py, changelog.d/ce-read-dedupe.md, AGENTS.md, README.md, docs/HOOKS.md, .claude/plans/plan-ce-read-dedupe.md

(AGENTS.md, README.md and docs/HOOKS.md are written only by `python3 scripts/gen-docs.py`; a dry run with a stub hook in a scratch copy changed exactly these three and not INDEX.md. `tests/test_structure.py` (UNWIRED dict) and the three generated docs are shared collision files. NOT touched: `dispatch-registry.json`, `.claude/settings.json`, `tests/gate_red_cases.py`, `lint-baseline.json`.)

## Agreed rules checked
- G-040: source <=300 lines, test files <=200 lines (split by job, shared setup in `tests/read_dedupe_helpers.py`), no module-level mutable state (constants only), one helper for repeated checks. Touches: yes, honoured.
- G-041 / G-034 / G-027 / G-019: not applicable (no Allure, no Godot, no owner ask).

## Phase 0 - design precheck and evidence
Data model: per-session JSON file `.claude/hooks/.state/read-dedupe-<session>.json`. Shape: `{"paths": {normpath: {"reads": int, "q": int, "rows": [{"start": int, "end": int}, ...]}}}`. The value lives in one new hook file; no resident process, no daemon (CE `hook_daemon.py`/`fast_path.py` are SKIP: bash 3.2, no resident process). The model covers every file the change touches.

Why `.claude/hooks/.state` and not `.claude/runtime` (loop-detect.py:32): `.state` is git-ignored (`.gitignore:37`), is the sibling location of `batch-reads-nudge.py:125`, and `tests/test_hook_inventory.py:79` already exempts it from the "unclassified file in hooks dir" check; the ignore status of `.claude/runtime` is unverified.

Prior searches (run by the reviewer, recorded here): `review-record.py rejections search "read dedupe"` hits e2e-lane-a and fleet-a2b-d1-d3, both unrelated to this change; the one lesson that applies is e2e-lane-a's "mutation-proof overclaim": this plan claims only mutants that the implementer actually runs, with the failing output pasted. `knowledge-ledger.py search` hit reflection-8e1ccdb77537, unrelated and wontfix. No validated prior match.

Gap re-check on this worktree (cut from origin/main):
- `.claude/hooks/batch-reads-nudge.py:157` returns unless `tool_name == "Bash"`; it counts consecutive read-only Bash commands (`:128-147`), one integer per session, no path or range. It does NOT cover the Read tool or overlap.
- `.claude/hooks/loop-detect.py:4-7` (registry-wired) fires on the 3rd byte-identical `(tool, input)` call within a 20-call window. It misses overlapping-different ranges (offset 1/limit 100, then 50/100, then 80/100), repeats beyond 20 calls, and has no write invalidation (Read, Edit, Read, Edit, Read of one file false-fires there; it must not here). The residual gap is overlap + write-clear + no window.
- No hook in the worktree matches `read.dedupe|read_dedupe`; only the CE reference `ce-src/harness/hooks/read_dedupe.py`.
- Unwired pattern: `tests/test_structure.py:226-238` `UNWIRED` dict; `:359-366` `test_the_inert_list_does_not_hide_a_wired_hook` FAILS if a name is in UNWIRED and also has a dispatch-registry row or a settings.json command. So: UNWIRED entry, NO registry row.
- Read payload from a real transcript: `{'file_path': ..., 'offset': 58, 'limit': 40}`. `offset` and `limit` are optional; when omitted Read returns up to its default page (2000 lines), NOT the whole file.

## Design (adapted from CE read_dedupe.py, not copied)
- PostToolUse, advisory, exit 0 always, nothing on stderr. Hint goes out as `{"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": note}}` on stdout (only form the model sees, batch-reads-nudge.py:23-28).
- `Read` records a read. `Edit`, `Write`, `MultiEdit`, `NotebookEdit` clear that path. Others ignored. Path = `file_path` (or `notebook_path`), `os.path.normpath`.
- Range: `start = offset if a positive int (not bool) else 1`; `end = start + (limit if a positive int else DEFAULT_LIMIT) - 1`, `DEFAULT_LIMIT = 2000` (the Read default page; stated assumption). No None ranges: a bare `Read(f)` is lines 1-2000. Overlap: `left_start <= right_end and right_start <= left_end`.
- Count semantics (separate from the row cap): per path, `reads` = monotonic count of Reads since the last write; `q` = monotonic count of Reads that overlapped at least 2 retained rows (i.e. a 3rd-or-later overlapping read). A hint fires when `q >= 1 and (q - 1) % EVERY == 0` with `EVERY = 3`, so on overlapping reads 3, 6, 9, ... Because `q` does not depend on how many rows survive the cap, cadence is unchanged past 20 reads. `rows` keeps the last `MAX_ROWS = 20`; at most `MAX_PATHS = 200` paths (oldest dropped).
- Hint text: `[ck read-dedupe] <path> lines <a>-<b> read <reads> times this session with no edit between. If it is still in your context, use it; if you need a spot, Grep or read a narrow range. Ignore after a context compaction. Silence with CK_NO_READ_DEDUPE=1.`
- Session key from `session_id`, sanitised like loop-detect.py:31 (`nosession` if absent).
- Write-clear and concurrency: the state is a load-modify-save of one file per session with an atomic `os.replace`, no lock. A parallel Read and Edit of one file in the same tool batch can interleave so that the Read's save resurrects rows the Edit just cleared, which can produce one FALSE hint; a lost Read row only under-fires. Accepted because the hint is advisory and the window is one parallel batch; stated in Risks. (The earlier "lost row = under-fire only" claim was incomplete and is corrected here.)
- Fail open: broken stdin, wrong shapes, unwritable or corrupt state all exit 0 with empty stderr. If `_save` fails, the hint computed from the in-memory state is STILL emitted (the user-visible value is the hint; losing persistence only under-fires later). Asserted by a test.
- stdlib only, py3.9 syntax (no `X | None`, no `match`).

Canonical anchors (so mutant replacements match exact source): the implementer writes these as single lines exactly as shown, each under 100 chars:
`THRESHOLD = 2` (overlapping retained rows needed; named so the mutant can raise it), `EVERY = 3`, `MAX_ROWS = 20`, `DEFAULT_LIMIT = 2000`, `        return left_start <= right_end and right_start <= left_end` (in `_overlaps`), `    paths.pop(key, None)  # WRITE-CLEARS`, `    session = _safe(payload.get("session_id"))`, `    sys.stdout.write(_envelope(note) + "\n")` (in `_emit`), `    sys.exit(main())`.

## Steps (order is dependency order)
1. **Create `.claude/hooks/read-dedupe.py`** (about 140 lines). Docstring in batch-reads-nudge style (WHY / WHAT / delivery / opt-out `CK_NO_READ_DEDUPE=1` / owner wiring recipe). Small single-job functions: `_safe`, `_norm`, `_range`, `_overlaps`, `_state_path`, `_load`, `_save` (atomic temp + `os.replace`, returns bool), `observe(state, kind, path, rng)` (pure; returns hint or ""), `_envelope`, `_emit`, `main`. Uses the anchors above. Done when `echo '{}' | python3 .claude/hooks/read-dedupe.py` exits 0 silently.
2. **Edit `tests/test_structure.py`**: add to `UNWIRED` after `post-implement.sh` (`:236-237`): `"read-dedupe.py": "ships unwired (settings.json is owner-only); owner wires PostToolUse matcher Read|Edit|Write|MultiEdit|NotebookEdit"`. The existing `TestHookWiringIsHonest` tests (`:351-377`) are the shipping/unwired check; no duplicate test is written in the new files. Done when `pytest tests/test_structure.py -k Wiring tests/test_hook_inventory.py` passes.
3. **Create `tests/read_dedupe_helpers.py`** (<=200 lines), imported by BOTH test files (`from read_dedupe_helpers import ...`; the implementer first confirms how existing tests import sibling modules such as `gate_red_cases`, e.g. rootdir/`tests` on sys.path with no `__init__.py`, and adapts the import form; UNVERIFIED). Contents: `HOOK` path, `run_hook(hook, tmp_path, tool, tool_input, session="s1", env=None, raw=None)` mirroring `tests/test_batch_reads_nudge.py:30-40` (`CLAUDE_PROJECT_DIR=tmp_path`, `CK_NO_READ_DEDUPE` popped, `cwd=tmp_path`), `read(...)` and `edit(...)` payload builders, `hint_of(result)` (parses stdout JSON, returns additionalContext or ""), `mutant_copy(tmp_path, old, new)` (copies the hook source, asserts `old in source`, replaces, asserts the result differs, returns the path), `state_rows(tmp_path, session)`.
4. **Create `tests/test_read_dedupe.py`** (<=200 lines), against the real hook. Per-step expectations:
   - `test_silent_on_first_and_second_read`.
   - `test_hints_on_the_third_overlapping_read`: reads 1 and 2 silent, read 3 hint naming the path; rc 0, stderr empty, stdout parses as the additionalContext JSON.
   - `test_overlapping_but_not_identical_ranges_count`: offset/limit 1/100, 50/100, 90/30 -> silent, silent, hint (loop-detect would stay silent).
   - `test_disjoint_ranges_do_not_count`: 1-10, 20-30, 40-50 -> silent x3.
   - `test_bare_read_is_the_default_page`: bare `Read(f)` overlaps a 50/10 read; bare read followed by 3000/10 is disjoint.
   - `test_a_write_clears_the_path`: sequence R, R, Write, R, R, R -> silent x5 (reads 1-2, the write itself, and the first two post-write reads), hint on the last (the 3rd post-write overlapping read). Also R, R, Edit, R -> silent.
   - `test_a_write_to_another_file_does_not_clear`: R(a), R(a), Write(b), R(a) -> hint.
   - `test_sessions_and_paths_are_independent`.
   - `test_cadence_is_every_third`: 30 whole-file reads of one path -> hints exactly at reads 3, 6, ..., 30, silent elsewhere.
   - `test_state_is_bounded_and_cadence_survives_the_cap`: after the 30 reads `len(rows) <= 20`, and the hint pattern past read 20 is unchanged (hints at 21, 24, 27, 30); the file stays under a small size cap.
   - `test_env_opt_out_silences`.
   - `test_non_read_tools_are_ignored` (Bash, Grep, Glob).
   - `test_fails_open`: malformed stdin, non-dict JSON, missing `tool_input`, boolean/str offset or limit, corrupt state file, state dir blocked by a regular file -> rc 0, stdout empty, stderr empty.
   - `test_hint_still_emitted_when_the_save_fails`: seed 2 overlapping reads, `chmod 0o500` the `.state` dir, 3rd read -> hint emitted, rc 0, stderr empty; restore the mode in a finally; skipped when `os.geteuid() == 0`.
5. **Create `tests/test_read_dedupe_mutants.py`** (<=200 lines) - the red case. Each mutant is applied to a copy via `mutant_copy` (the helper fails the test if the replacement is a no-op) and has its OWN scenario, chosen so the real hook passes and the mutant fails; the test asserts both (real passes, mutant fails). Only mutants that are run are claimed; the implementer pastes each failing assertion into the PR:
   - `THRESHOLD = 2` -> `THRESHOLD = 99`: scenario three overlapping reads, expects a hint on the 3rd; mutant silent.
   - `EVERY = 3` -> `EVERY = 1`: scenario five overlapping reads, expects silence on 4 and 5; mutant hints.
   - `paths.pop(key, None)  # WRITE-CLEARS` -> `pass  # WRITE-CLEARS`: scenario R, R, Write, R, expects silent; mutant hints.
   - `return left_start <= right_end and right_start <= left_end` -> `return True`: scenario disjoint 1-10, 20-30, 40-50, expects silent; mutant hints.
   - `session = _safe(payload.get("session_id"))` -> `session = "x"`: scenario two reads in s1 then one in s2, expects silent; mutant hints.
   - `_envelope(note)` -> `note` in the `_emit` line: scenario third read, expects stdout to parse as JSON with additionalContext; mutant writes plain text.
   - `sys.exit(main())` -> `sys.exit(main() or 1)`: scenario third read, expects rc 0; mutant rc 1.
   - `MAX_ROWS = 20` -> `MAX_ROWS = 10**6`: scenario 30 reads, expects `len(rows) <= 20`; mutant keeps 30.
6. **Run `python3 scripts/gen-docs.py` (write mode)**, regenerating AGENTS.md, README.md and docs/HOOKS.md (published hooks +1; the reachable count is unchanged because the hook is in UNWIRED). Never hand-edit counts. Then `--check`.
7. **Create `changelog.d/ce-read-dedupe.md`**: `### Hooks` / `- Added: read-dedupe.py ...` (ships unwired, with the owner wiring recipe). Check: `python3 scripts/build-changelog.py --check`.
8. **Owner wiring recipe** (in the hook docstring and the changelog bullet; not performed): add a PostToolUse command to `.claude/settings.json` running `python3 "$ROOT/.claude/hooks/read-dedupe.py"` with matcher `Read|Edit|Write|MultiEdit|NotebookEdit` (same shape as `settings.json:150-156`); run it directly, not via dispatch.sh, which prefixes output and breaks the JSON (batch-reads-nudge.py:27-28). Then remove the UNWIRED entry. All owner-only.

## Testing strategy and validation
```
python3 -m pytest tests/test_read_dedupe.py tests/test_read_dedupe_mutants.py tests/test_structure.py tests/test_hook_inventory.py -q
ruff check .claude/hooks/read-dedupe.py tests/read_dedupe_helpers.py tests/test_read_dedupe*.py
python3 scripts/gen-docs.py --check
python3 scripts/build-changelog.py --check
python3 scripts/gen-plan-index.py --check
wc -l .claude/hooks/read-dedupe.py tests/read_dedupe_helpers.py tests/test_read_dedupe*.py   # <=300 / <=200
python3 -m pytest tests/ -q    # once, at the end
```

## Done when
- Hook exists, advisory, fails open, ships UNWIRED with a reason; no registry or settings row added.
- New tests green; all eight mutants caught on their own scenarios, with the failing output pasted; the no-op guard passes.
- gen-docs, changelog and plan-index checks clean; full suite zero failures.
- Plan reviewed and recorded before edits.

## Code Quality
Every function <=50 lines and does one job; the hook file <=300 lines, each test file <=200 lines; no module-level mutable state (frozenset/int/str constants only); shared test setup in `tests/read_dedupe_helpers.py`; ruff line length 100; py3.9 syntax.

## Rollback
Delete `.claude/hooks/read-dedupe.py`, `tests/read_dedupe_helpers.py`, the two test files and the changelog fragment; revert the `UNWIRED` entry; re-run gen-docs. Nothing is wired, so no runtime effect to undo. State files are git-ignored.

## Risks / UNVERIFIED
- UNVERIFIED: `DEFAULT_LIMIT = 2000` is the Read default page; if Claude Code changes it, a bare read's range shifts (only affects overlap precision, not correctness of the hint mechanism).
- UNVERIFIED: how tests import `tests/` sibling helper modules (step 3).
- False hints: (a) a parallel Read+Edit batch can resurrect cleared rows (no lock; see Design); (b) a file changed via Bash (`sed -i`, a formatter) is not seen as a write; (c) a re-read after context compaction is legitimate. All mitigated by the advisory wording and the opt-out; none blocks anything. Lost Read rows only under-fire.
- Value is bounded and overlaps loop-detect for verbatim repeats; the owner may prefer to skip. Cheap (about 140 lines) and inert, so the downside is small.
- Shared collision files: `tests/test_structure.py`, AGENTS.md, README.md, docs/HOOKS.md; rebase and re-run gen-docs after each other package merges.
