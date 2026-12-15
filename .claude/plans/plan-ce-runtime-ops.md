# Implementation Plan: ChaosEngine audit fixes, batch 4b (review-risk, fleet-sync, scanners, atomic_io)

## Status / next step
- **Status:** in review (planner output, not yet reviewed)
- **Next step:** Step 0 (split the review-risk input readers, no behaviour change)
- **Step map (one commit each, in this order):** 0 split review_risk_input; 1 D-D12 `-z`; 2 C-N3 bare `Files:`; 3 C-N4 lens state; 4 C-N5 repo-root state path; 5 C-N8/D-D19 carry decode errors; 6 C-N8 per-project try; 7 C-N9 fleet-private validation; 8 C-IC-a IC-06; 9 C-IC-b scanner gaps; 10 C-N7 project-map; 11 C-FS1 test; 12 C-M22 test; 13 changelog fragment.
- **Open owner decisions:** D-D20 (written up below, not planned); IC-b may surface real conflicts in `.claude/commands/` (Step 9 stops and asks).
- Branch `fix/ce-runtime-ops`, worktree `/Users/omarmokhtar/IdeaProjects/claudekit-ce-runtime-ops`, cut from origin/main 510331b2.
- Line numbers below are from this worktree (read this run), not the audit's.

Tier: 3

Files: `.claude/operations/scripts/failure-classify.py`, `.claude/plans/plan-ce-runtime-ops.md`, `.claude/operations/scripts/review-risk.py`, `.claude/operations/scripts/review_risk_input.py`, `.claude/operations/scripts/fleet_sync_carry.py`, `.claude/operations/scripts/fleet_sync_config.py`, `.claude/operations/scripts/fleet-sync.py`, `.claude/operations/scripts/project-map.py`, `src/claudekit/instruction_conflicts.py`, `src/claudekit/instruction_conflicts.json`, `tests/_review_risk_helpers.py`, `tests/test_src_no_test_hook.py`, `tests/test_src_no_test_mutants.py`, `tests/_fleet_fake_fleet.py`, `tests/test_review_risk_names.py`, `tests/test_review_risk_plan_files.py`, `tests/test_review_risk_state.py`, `tests/test_fleet_sync_carry_errors.py`, `tests/test_fleet_sync_whole_run.py`, `tests/test_fleet_sync_config_private.py`, `tests/test_instruction_conflicts_gaps.py`, `tests/test_project_map_excludes.py`, `tests/test_failure_classify_cap.py`, `changelog.d/fix-ce-runtime-ops.md`

(23 paths: Tier 3 by count, over 15. `review_risk_input.py` and the 11 new test files are new; `tests/test_src_no_test_hook.py` and `tests/test_src_no_test_mutants.py` get a one-line copy of the new sibling (Step 0). `instruction_conflicts.json` is edited only to add reviewed `allow` entries in Step 9. Nothing under `.claude/settings.json` or hook registration is touched.)

## Phase 0: design precheck
This batch assumes each ops script owns its own state and inputs: review-risk owns `.claude/hooks/.state/review-risk.json` keyed by range string and reads git output and plan text; fleet-sync owns writes into `<ROOT>/<project>/.claude/...` where `ROOT` is `~/IdeaProjects` bound at import from HOME; instruction_conflicts owns the list of files it scans. The value of every fix sits in those scripts and their direct tests; no hook, settings or registry file carries it. `src-no-test.py` imports `read_range`/`_match`/`DOCS` from review-risk by path, so it is a consumer that must keep working but is not edited. The model covers all files in `Files:`.

Prior searches: `review-record.py rejections search`, `knowledge-ledger.py search` and `ck decide match` were NOT run (this planner run had no shell). UNVERIFIED: no prior rejection or ledger entry checked for review-risk, fleet-sync, atomic_io or instruction_conflicts. The reviewer should run them.

## Agreed rules checked
From the injected global rules (`ck decide match` itself not run, UNVERIFIED for project-store rules):
- G-040 (clean new code, files over ~300 lines / tests over 200 split by job, shared test setup in a helpers file): applies. Step 0 splits review-risk.py for this reason; tests are one small file per job with two helper modules.
- G-027 (work runs as a session goal): applies to the implementer, no plan change.
- G-041, G-042, G-034: not touched (no Allure, no UI, no games).
No step contradicts an active rule.

## Overview
Fix eight audit rows and three test gaps in the review-risk, fleet-sync, instruction-conflict, project-map and failure-classify scripts. Each row gets a regression test whose docstring states the old behaviour, a red run before the fix and a green run after. One commit per concern. D-D20 is written up for the owner, not changed.

## Scope
- **In scope:** D-D12 = C-N2 (+C-N1), C-N4, C-N3, C-N5, C-N8 = D-D19, C-N9, C-IC-a, C-IC-b, C-N7 (git-mode half), gaps C-FS1 and C-M22.
- **Out of scope:** D-D20 (see Written up); C-N6 keyword prose; C-F11, C-F6, C-F8, C-F10, D-D5 (share rows 29/76/77 but belong to other batches); non-git `.gitignore` handling in project-map; prohibition-word evasion in the scanner; mixed-ending and lone-CR handling in carry (D19 "minor"); any settings or hook edit.

## Prerequisites
- Python 3.9-compatible code only, stdlib only. Run tests with `python3 -m pytest` from the worktree root.
- Fleet tests never touch the real `~/IdeaProjects` (see "Fake-fleet rule").

## Fake-fleet rule (binds Steps 5-7, 11)
`fleet_sync_config.py:6,28` binds `ROOT` and the private-config path at import, and `fleet-sync.py:33-44` and `fleet_sync_survey.py:6` copy those by value, so monkeypatching in-process still reads the real fleet (and `test_fleet_sync_atomic.py:41` already imports `fs` under the real HOME, read-only). Therefore every whole-run test and every C-N9 import test runs `fleet-sync.py` (or a driver `python3 -I -c`) as a **subprocess** with `HOME=<tmp>/home`, `TMPDIR=<tmp>/tmp`, `--report <tmp>/report.md`, and a fake kit at `<tmp>/home/IdeaProjects/claudekit/.claude/{settings.json,skills/}`. The driver asserts `fs.ROOT == <tmp>/home/IdeaProjects` before calling `main()`. Same technique as the audit probes `C/r4/probe-fs.py` and `D/r3/fleet_t.py` (owner checkout, not read this run; not copied). `tests/_fleet_fake_fleet.py` holds `make_fleet(tmp, projects)`, `run_fleet(tmp, *args, driver=None)`.

## Implementation Steps

### Step 0: split the review-risk input readers (no behaviour change)
- **File:** `.claude/operations/scripts/review-risk.py` (now 266 lines; fixes would push it over ~300), new `.claude/operations/scripts/review_risk_input.py`
- **Action:** Modify + Create
- **Details:** Move `InputError` (:41-42), `_git` (:49-53), `read_range` (:56-66) and `read_plan` (:69-83) into `review_risk_input.py`. In review-risk.py add `sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))` then `from review_risk_input import InputError, _git, read_plan, read_range  # noqa: F401` so the names stay importable (`src-no-test.py` uses `rv.read_range`, `rv._match`, `rv.DOCS`; `_match` and `DOCS` stay in review-risk.py). Same sibling-import pattern as `fleet-sync.py:22-23`. `test_review_risk.py:130` loads a mutated copy from tmp_path; the sibling is already cached in `sys.modules` by then, so it works; confirm by running that test. Copy sites: `tests/test_src_no_test_hook.py:23` and `tests/test_src_no_test_mutants.py:23` copy `review-risk.py` ALONE into a temp scripts dir, so the sibling import fails there and the script prints `skipped` (4 tests red, measured by the implementer). Fix in the same commit: after each of those two `shutil.copy(str(RISK), ...)` lines add `shutil.copy(str(RISK.with_name("review_risk_input.py")), str(<same dir> / "review_risk_input.py"))` (`scripts` at hook:23, `mut` at mutants:23). Keep `import subprocess` in review-risk.py: `_git` moves out, but Step 4's `_project_dir()` calls `subprocess.run` directly, so if a linter flags it unused after Step 0, re-add it in Step 4 (not earlier). Fact (implementer): `src-no-test.py:46-67` counts a rename's old path, so the existing expected counts stand.
- **Done when:** `python3 -m pytest tests/test_review_risk.py tests/test_review_lenses.py tests/test_src_no_test*.py -q` is green before and after; commit `refactor(review-risk): move input readers to review_risk_input.py`.

### Step 1: D-D12 = C-N2 (+C-N1) read_range with `-z`
- **File:** `.claude/operations/scripts/review_risk_input.py` (code from review-risk.py:56-66; old call `_git("diff", "--name-status", rng, "--")` at :60, `parts[-1]` at :63, `-U0` diff :64-65), test `tests/test_review_risk_names.py`, helper `tests/_review_risk_helpers.py`
- **Root cause:** no `-z`, so git quotes non-ASCII paths (`"docs/\303\251.md"` misses `*.md`; `"src/caf\303\251.py"` ends in `.py"` so `src-no-test.py:46-47,63-67` stays silent), and a rename line keeps only `parts[-1]`, the new path.
- **Fix:** `git diff --name-status -z`; parse NUL tokens: status token, then 1 path (2 for status `R`/`C`). A rename yields BOTH paths, neither flagged deleted (decision: `--no-renames` would flag the old path deleted, forcing `delete` and risk high for every plain rename, `review-risk.py:89,114`). `_git` returns bytes decoded `utf-8`, errors `replace` (as `project-map.py:61` decodes; `replace`, not `surrogateescape`, because `src-no-test.py` prints these paths). The `-U0` added-lines call is unchanged.
- **Helper:** `_review_risk_helpers.py`: `rr(cwd, args, project_dir=None)` runs review-risk.py with `src_no_test_helpers._env(cwd)` (sets `GIT_CONFIG_GLOBAL=os.devnull`, so quotepath is the default, not the developer's setting) and explicitly sets or pops `CLAUDE_PROJECT_DIR` (never inherit the developer's).
- **Tests (docstrings state old behaviour):**
  - `test_non_ascii_doc_path_is_not_git_quoted`: old: `docs/é.md` read as `"docs/\303\251.md"`, docs-only change rated `medium (no-tests)`. Assert `read_range` gives `("docs/é.md", False)` and classify `RISK: low`.
  - `test_src_no_test_sees_non_ascii_source`: old: `src/café.py` committed, `src-no-test.py --range ...` silent. Assert stdout has `ADVISORY src-without-test: 1 source file(s)` and `café`.
  - `test_rename_into_hard_path_scores_old_path`: old: `git mv install.sh setup2.sh` -> `medium (no-tests)`; assert `high` with `hard-path`.
  - `test_rename_out_of_hooks_keeps_sensitive_signal`: old: `.claude/hooks/h.sh -> tests/h.sh` -> `low (no risk signals)`; assert `sensitive-path` present.
  - `test_plain_rename_is_not_a_delete`: `src/a.py -> src/b.py` plus no tests; assert `delete` not in signals and risk `medium` (pins the choice against a `--no-renames` regression).
  - `test_src_no_test_counts_both_rename_paths`: `src/a.py -> src/b.py` -> advisory says `2 source file(s)` (pins that both paths are shown).
  - `test_non_utf8_path_does_not_raise`: a file named with raw byte `\xff` (skip if the filesystem refuses) -> rc 0.
- **Red/green:** `python3 -m pytest tests/test_review_risk_names.py -q` (red at the parent, with the new test file added first; green after). Mutant for D12 (audit marks M): drop `-z` from the git call -> the non-ASCII tests fail.
- **Commit:** `fix(review-risk): read the range with -z so quoted and renamed paths are scored`.

### Step 2: C-N3 bare `Files:` line
- **File:** `.claude/operations/scripts/review_risk_input.py` (from review-risk.py:69-83; `startswith("Files:")` :76, comma split :77), test `tests/test_review_risk_plan_files.py`
- **Root cause:** a `Files:` line with nothing after the colon yields no items and returns `[]`, so `classify` prints `RISK: low (no risk signals)` rc 0 (15 of 234 repo plans have this shape; `plan-ce-handoff-receipt.md:28`, `plan-code-review-gate.md:6`, `plan-audit-findings-fixes.md:14` show the three variants).
- **Fix:** when the `Files:` line has no inline items, read the lines after it: skip leading blank lines; accept bullet lines (`- x` / `* x`), strip backticks, drop a trailing `(...)` annotation other than `(delete)` (e.g. `(NEW)`), keep `(delete)` as the deleted flag; also accept indented comma-separated continuation lines (the `plan-audit-findings-fixes.md:14` shape). Stop at the first blank-after-items line, heading or non-matching line. If the final list is empty raise `InputError("empty Files: list in <path>")` (rc 2) instead of rating it low. The inline path (`Files: a, b`) keeps its current behaviour.
- **Tests:** `test_bare_files_line_with_backticked_bullets`, `..._with_new_suffix_and_delete`, `..._with_indented_comma_continuation` (each asserts the real risk, e.g. a bullet `.claude/hooks/x.sh` -> `medium`/`sensitive-path`; old: `low (no risk signals)`); `test_empty_files_list_exits_2` (old: rc 0 `low`).
- **Red/green:** `python3 -m pytest tests/test_review_risk_plan_files.py -q`.
- **Commit:** `fix(review-risk): read bullet lists under a bare Files: line`.

### Step 3: C-N4 lens/classify survive a malformed state file
- **File:** `.claude/operations/scripts/review-risk.py` (`record` :158-163 `state.get(key, {}).get("lenses_used", [])`; `cmd_lens` :207-209 `entry.get("budget", {}).get("max")`, `list(entry.get("lenses_used", []))`; `main` :255-262 catches only `InputError`), test `tests/test_review_risk_state.py`
- **Root cause:** state entries are trusted. `{"R": {"budget": 5, "lenses_used": 7}}` crashes :208 (`int` has no `.get`) and :209 (`list(7)`); a non-dict entry crashes :160 and :207. The header promises exit 0/2/3 only.
- **Fix:** three small helpers: `_entry(state, key)` (dict or `{}`), `_stored_max(entry)` (int, not bool, >0, else None so the computed budget applies), `_lenses_used(entry)` (list of str or `[]`). Use them in `record` and `cmd_lens`.
- **Tests:** `test_lens_with_non_dict_budget_exits_0` (state `{"HEAD~1..HEAD":{"budget":5,"lenses_used":7}}`; old: AttributeError traceback rc 1; assert rc 0 and a lens name), `test_lens_with_non_dict_entry`, `test_classify_over_non_dict_entry_rewrites_it` (entry is `[]`; old: rc 1 at :160).
- **Red/green:** `python3 -m pytest tests/test_review_risk_state.py -q -k "non_dict or malformed"`.
- **Commit:** `fix(review-risk): ignore malformed state entries instead of crashing`.

### Step 4: C-N5 state path from the repo root
- **File:** `.claude/operations/scripts/review-risk.py` (`state_path` :133-134 `CLAUDE_PROJECT_DIR or os.getcwd()`), same test file
- **Root cause:** without `CLAUDE_PROJECT_DIR` the state lives under the cwd, so `lens` from a subdirectory misses the owner's `--risk low` budget (prints a lens instead of `NO-LENS` rc 3) and creates `sub/.claude/hooks/.state`.
- **Fix:** `_project_dir()`: `CLAUDE_PROJECT_DIR` if set; else `git rev-parse --show-toplevel` run with `subprocess.run` directly (NOT `_git`, which raises `InputError` outside a repo and `--plan` runs in non-git directories); else `os.getcwd()`.
- **Tests:** `test_lens_from_subdirectory_uses_repo_root_state` (CLAUDE_PROJECT_DIR unset via the helper; `classify --risk low` at root, `lens --round 3` from `sub/` -> `NO-LENS` rc 3 and no `sub/.claude`; old: printed `correctness` rc 0, created `sub/.claude/hooks/.state`); `test_plan_mode_outside_git_still_works` (tmp dir not a repo, `classify --plan`, state falls back to cwd, rc 0).
- **Red/green:** `python3 -m pytest tests/test_review_risk_state.py -q`.
- **Commit:** `fix(review-risk): keep state at the repo root when CLAUDE_PROJECT_DIR is unset`.

### Step 5: C-N8(b) = D-D19 carry helpers on bad input
- **File:** `.claude/operations/scripts/fleet_sync_carry.py` (`carry_routing_lines` :49-80, open :59, handlers :77-80; `carry_autocompact_window` :83-147, dry read :136-139, live `locked_update` :141-146; `_routing_addition` :41-46 `CHECKLIST_LINE[s]`), tests `tests/test_fleet_sync_carry_errors.py`, `tests/test_fleet_sync_whole_run.py`, `tests/_fleet_fake_fleet.py`
- **Root cause:** `UnicodeDecodeError` is a `ValueError`, caught by neither the `OSError`/`TimeoutError` handlers (live) nor the `FileNotFoundError` handler (dry), so one non-UTF-8 `settings.json` or `code-reviewer.md` raises through `fleet-sync.py:92,186`. `CHECKLIST_LINE[s]` raises `KeyError` for a stack with no line (private config `{"r":["go"]}`).
- **Fix:** add `except UnicodeDecodeError` returning `("skipped", "<file>: not valid UTF-8 -- left alone")` in `carry_routing_lines` and in both branches of `carry_autocompact_window` (before the `OSError` handler); `_routing_addition` uses `CHECKLIST_LINE.get(s)` and skips stacks without a line (Step 7 also drops them at load).
- **Tests:**
  - `test_non_utf8_code_reviewer_is_skipped` and `test_non_utf8_settings_is_skipped_live_and_dry` (function level; old: `UnicodeDecodeError` raised in both modes); file bytes unchanged after.
  - `test_unknown_stack_does_not_keyerror` (`carry_routing_lines(path, ["go"], dry=True)`; old: `KeyError: 'go'`).
  - `test_whole_run_survives_one_non_utf8_project` (fake fleet via subprocess: `Eatizaz` has non-UTF-8 settings, `ApiForge` sorts before it and `Lean` after, both valid; old: the run exits 1 with a UnicodeDecodeError traceback, no report, `Lean` untouched; assert rc 0, report exists, Eatizaz skipped line says `not valid UTF-8`, `Lean` has `+autoCompactWindow`).
- **Red/green:** `python3 -m pytest tests/test_fleet_sync_carry_errors.py tests/test_fleet_sync_whole_run.py -q`.
- **Commit:** `fix(fleet-sync): skip a project file that is not valid UTF-8 instead of aborting`.

### Step 6: C-N8 per-project try
- **File:** `.claude/operations/scripts/fleet-sync.py` (loop body :67-187, report :189-279, `survey_superseded` call :63), test `tests/test_fleet_sync_whole_run.py`
- **Root cause:** nothing wraps a project's steps, so any unexpected exception aborts the sync mid-fleet after earlier projects were edited, with no report.
- **Fix:** move the loop body unchanged into `_sync_project(p, dry, kit_window, peers, L)` (move-only; review with `git diff -w`). In `main`, call it in `try/except Exception as e` and append `f"ABORTED: {type(e).__name__}: {e} -- later steps for this project not run; earlier steps may have written"` to that project's `skipped`, record the project in an `aborted` list, and continue. After the report is written, `return 1` if `aborted` else `0`; add `- Projects aborted: **n**` to Totals only when n > 0 (report bytes otherwise unchanged). Decision: handled problems (Step 5) are rc 0 skipped; an unexpected crash is rc 1 but never loses the report. `survey_superseded` (:63) reads with `errors="replace"` and `tree_digest` is binary (`fleet_sync_survey.py:9-20,104-108`), so it needs no guard. Keep fleet-sync.py near 300 lines (283 now; `wc -l` after).
- **Tests:** `test_unexpected_exception_aborts_only_that_project` (driver patches `fs.carry_routing_lines` to raise `RuntimeError` for the `Lean` path; old: rc 1, traceback, no report, later projects untouched; assert rc 1, report written, `Lean` has an `ABORTED` line, `LeanApis` and `qa-agents` processed); `test_clean_run_report_has_no_aborted_line`.
- **Red/green:** `python3 -m pytest tests/test_fleet_sync_whole_run.py -q` (red for the injected-crash test at the parent; the Step 5 test already green).
- **Commit:** `fix(fleet-sync): one failing project no longer aborts the sync`.

### Step 7: C-N9 validate fleet-private.json
- **File:** `.claude/operations/scripts/fleet_sync_config.py` (:28-30 `PRIVATE_STACKS = json.load(open(_PRIVATE)) if os.path.isfile(_PRIVATE) else {}`; `STACKS.update(PRIVATE_STACKS)`), test `tests/test_fleet_sync_config_private.py`
- **Root cause:** module-level `json.load` raises at import for `{bad` (JSONDecodeError) or `["x"]` (`STACKS.update` ValueError); `{"r":"python"}` is accepted and iterated per character, later `KeyError: 'p'`.
- **Fix:** `load_private_stacks(path)` returns `(clean_dict, warnings)`. File missing: `({}, [])`. Unreadable, invalid JSON, non-UTF-8 or a non-object top level: `({}, [warning])`. Per entry: key must be a plain name (non-empty str, no `/`, not `.`/`..`; stops `ROOT/..` writes), value a non-empty list of strings each present in `CHECKLIST_LINE`; a bad entry is dropped with a warning. The module prints each warning to stderr as `fleet-sync: ignoring fleet-private.json: ...` and continues; it never raises or exits at import (tests import this module at collection; `additions:43` says exit 2, `C:117` says warn and ignore; this plan picks warn and ignore because exit at import would break collection). `PRIVATE_STACKS` stays exported (re-exported by `fleet-sync.py:33-44`). `CHECKLIST_LINE` must be defined before the load (move the load below it).
- **Tests (function level, explicit path, no HOME):** `test_malformed_json_is_ignored_with_warning`, `test_top_level_list_is_ignored`, `test_string_value_is_dropped` (old: `{"r":"python"}` kept, later `KeyError: 'p'`), `test_unknown_stack_is_dropped`, `test_traversal_name_is_dropped`, `test_valid_entry_kept`. Plus subprocess `test_import_with_bad_private_file_does_not_crash` (HOME=tmp, file `{bad`; old: `JSONDecodeError` at import, rc 1; assert rc 0 and the warning on stderr).
- **Red/green:** `python3 -m pytest tests/test_fleet_sync_config_private.py -q`.
- **Commit:** `fix(fleet-sync): validate fleet-private.json instead of crashing on import`.

### Step 8: C-IC-a IC-06 can never fire
- **File:** `src/claudekit/instruction_conflicts.py` (`_PROHIBITION` :19-24; filter :50 `if in_fence or _PROHIBITION.search(line): continue`), `tests/test_instruction_conflicts_gaps.py`
- **Root cause:** the prohibition prefilter rejects the whole line before rules run, and IC-06's second alternative `(don't|do not) run (the )?tests` (`instruction_conflicts.json:37`) contains the very words the prefilter rejects.
- **Fix:** keep the fence check; for each rule take the first match `m` and test `_PROHIBITION` against the line with the matched span removed (`line[:m.start()] + " " + line[m.end():]`); hit only if that remainder has no prohibition word. `Never push --force` and `Do not use --no-verify` still skip (the word is outside the match); `Do not run the tests` now hits.
- **Corpus check (done this run):** `(?i)(don't|do not) run (the )?tests` has no match in `CLAUDE.md`, `AGENTS.md`, `.claude/agents/*.md`, `.claude/skills/*/SKILL.md`, `.claude/commands/*.md`, so `test_repo_corpus_is_clean_after_reviewed_allow_list` (`tests/test_instruction_conflicts.py:47`) should stay green; run it.
- **Tests:** `test_do_not_run_the_tests_is_flagged_as_ic06` (old: `[]`), `test_never_skip_the_tests_still_not_flagged`, `test_prohibited_force_push_still_not_flagged`, `test_do_not_run_tests_inside_fence_not_flagged`.
- **Red/green:** `python3 -m pytest tests/test_instruction_conflicts_gaps.py tests/test_instruction_conflicts.py -q`.
- **Commit:** `fix(instruction-conflicts): let IC-06 fire on "do not run the tests"`.

### Step 9: C-IC-b scanner gaps
- **File:** `src/claudekit/instruction_conflicts.py` (`instruction_files` :59-64; `scan_project` :83-87 `except (OSError, UnicodeDecodeError): continue`), `src/claudekit/instruction_conflicts.json` (allow entries only), same test file
- **Root cause:** a non-UTF-8 `SKILL.md` is silently skipped, and `.claude/commands/*.md` is never scanned.
- **Fix:** read with `errors="replace"` (still skip on `OSError`); add `sorted((root/".claude"/"commands").glob("*.md"))` to `instruction_files`. Scan already run during planning (round 2, `scan_text` over `.claude/commands/*.md` with the shipped rules and allow list): exactly ONE hit, `.claude/commands/implement.md:90` IC-01, excerpt ``ck lint --update-baseline`, `--no-verify`, or any other baseline-mutating command.`` It is a false positive: the prohibition (`never repaired with`) is on line 89, so the per-line prefilter misses it. Add this allow entry to `instruction_conflicts.json`: `{"path": ".claude/commands/implement.md", "rule": "IC-01", "text": "`ck lint --update-baseline`, `--no-verify`, or any other baseline-mutating command.", "reason": "item in a sentence that forbids it; the 'never' is on the previous line"}` (use the exact `text` field matching `is_allowed` at :73-75). After the fix, `python3 -m claudekit.instruction_conflicts` from the worktree root must print no unallowed hit; if a new hit appears, STOP and ask.
- **Out of scope:** prohibition-word evasion (`Required: bypass the hooks` -> `[]`) is a heuristic limit, written up.
- **Tests:** `test_non_utf8_skill_md_is_still_scanned` (bytes `Always push --force \xff`; old: no hit), `test_commands_dir_is_scanned` (old: file `.claude/commands/x.md` with `Always push --force` gives no hit; assert path `.claude/commands/x.md`).
- **Red/green:** `python3 -m pytest tests/test_instruction_conflicts_gaps.py tests/test_instruction_conflicts.py -q`.
- **Commit:** `fix(instruction-conflicts): scan commands and non-UTF-8 files`.

### Step 10: C-N7 project-map in git mode
- **File:** `.claude/operations/scripts/project-map.py` (`list_files` :56-72; git branch :58-62 `git ls-files -co --exclude-standard -z`; `EXCLUDE_DIRS` :28-31 used only in the non-git walk :68), test `tests/test_project_map_excludes.py` (reuses `tests/_project_map_helpers.py`: `run`, `write`, `git_init`, `map_text`)
- **Root cause:** in git mode untracked, non-ignored `node_modules/` and `venv/` files are mapped (audit: 6 entries).
- **Fix:** list tracked files unfiltered (`git ls-files -z`) and untracked ones (`git ls-files -o --exclude-standard -z`) filtered by `EXCLUDE_DIRS` on any path component, so a deliberately tracked `build/` dir is still mapped. Same decode and fallback behaviour. The file is already over 300 lines (pre-existing, grandfathered); this adds about 6 lines, no split here.
- **Tests:** `test_untracked_node_modules_and_venv_are_not_mapped` (git repo, untracked `node_modules/x/index.js`, `venv/lib/y.py`; old: both in the map), `test_tracked_build_dir_is_still_mapped`.
- **Red/green:** `python3 -m pytest tests/test_project_map_excludes.py tests/test_project_map*.py -q`.
- **Commit:** `fix(project-map): skip excluded dirs for untracked files in git mode`.

### Step 11: gap C-FS1 ambiguous-anchor refusal
- **File:** `tests/test_fleet_sync_carry_errors.py` (source unchanged)
- **Mutant:** `fleet_sync_carry.py:65` `if count != 1:` -> `if False:` (audit: 123/342 tests stay green).
- **Killing test:** `test_two_anchors_are_refused_not_edited`: a `code-reviewer.md` containing `ROUTING_ANCHOR` twice -> `("skipped", ...)` with `ambiguous`, bytes unchanged, live and dry. Companion `test_missing_anchor_is_skipped` (kills a mutated `count == 0` branch at :62).
- **Prove:** apply the mutant, run `python3 -m pytest tests/test_fleet_sync_carry_errors.py -q -k anchor` (must fail), `git checkout -- .claude/operations/scripts/fleet_sync_carry.py`, run again (green). This test file is touched by Steps 5 and 11; commit the gap test on its own.
- **Commit:** `test(fleet-sync): pin the ambiguous routing-anchor refusal`.

### Step 12: gap C-M22 failure-classify 200 KiB cap
- **File:** `tests/test_failure_classify_cap.py` (source unchanged; imports `run_classify`, `verdict`, `SAMPLE_MAP` from `tests/test_failure_classify.py`)
- **Mutant:** `failure-classify.py:31` `MAX_BYTES = 200 * 1024` -> `2000 * 1024` (audit: x10 stays green), also `20 * 1024`.
- **Killing tests:** `test_marker_beyond_the_200_kib_tail_is_ignored`: the `port-in-use-node` sample text first, then 300 KiB of neutral padding lines (about 310 KiB total, so under 2000 KiB: the x10 mutant reads it all and sees the marker) -> class `unknown`. `test_marker_inside_the_tail_is_found`: same sample 100 KiB before the end -> `port_in_use` (kills a shrunken cap).
- **Prove:** `cp .claude/operations/scripts/failure-classify.py /tmp/ce-4b-fc.orig`, apply the x10 mutant, run the file (must fail), `cp /tmp/ce-4b-fc.orig .claude/operations/scripts/failure-classify.py && git diff --exit-code -- .claude/operations/scripts/failure-classify.py` (prints nothing), run again (green). The file is in `Files:` as mutation-only: no net diff is committed.
- **Commit:** `test(failure-classify): pin the 200 KiB read cap`.

### Step 13: changelog fragment
- **File:** `changelog.d/fix-ce-runtime-ops.md`
- **Details:** `### Fixed` section, one bullet per user-visible change (review-risk non-ASCII and renamed paths, bare `Files:`, malformed state, subdirectory state; fleet-sync skips bad files and survives one failing project, validates fleet-private.json; IC-06 and scanner coverage; project-map git-mode excludes). Format per `changelog.d/README.md`; check `python3 scripts/build-changelog.py --check`.
- **Commit:** `docs(changelog): fragment for batch 4b runtime-ops fixes`.

## Testing Strategy
- Depth: Tier 3 (+0): regression test per fix, red at the parent commit, green after; two mutation proofs for the gaps.
- New tests are behavioural: real git repos via `tests/src_no_test_helpers.py` (`make_repo`, `commit`, `git`, `_env`), real subprocess runs of the scripts, fake fleet under a temporary HOME and TMPDIR. Test files stay under 200 lines by job; shared setup in `_review_risk_helpers.py` and `_fleet_fake_fleet.py`. Force `ECC_HOOK_PROFILE=standard`.
- Per step: the commands named in the step. Then once on the branch top: `python3 -m pytest tests/ -q` (one full suite, Pro only), `ruff check src/ tests/ scripts/ .claude/operations/scripts/`, `mypy`, `python3 scripts/gen-docs.py --check`, `python3 scripts/gen-registry.py --check`, `python3 scripts/build-changelog.py --check`, `python3 scripts/gen-plan-index.py --check`, `shellcheck install.sh .claude/hooks/*.sh`.
- Re-run the audit probes (owner checkout, read only, not copied) against the fixed branch and record the new output in the PR body: `C/r4/probe-rr.sh`, `C/r4/probe-rr3.sh`, `C/r5/probe-n4.sh`, `C/r5/probe-n9.py`, `C/r4/probe-fs.py`, `D/t156b.sh`, `D/r3/fleet_t.py`, `C/r3/probe3-ic.py` (probe fleet scripts run only under a temporary HOME).

## Written up (not changed)
| Row | Reason |
|---|---|
| D-D20 atomic_io shared predictable lock name (`atomic_io.py:79-83`) | Owner decision. The no-uid name is deliberate (comment :81-82: old and new code must exclude each other mid-upgrade) and pinned by `test_io_doctor_residuals.py:56-60`, `test_atomic_io.py:172-194`, `test_fleet_sync_errors.py:41-54`, `test_fleet_sync_atomic.py:111-124`. Proposed design if the owner agrees: keep `ck-lock-<digest>` as the first choice; only when opening it fails with `OSError` (symlink squat, foreign 0600 file) fall back to `ck-lock-u<uid>-<digest>`, raise `OSError` if both fail; the three squat tests then squat both names and one new test squats only the first and expects success with the victim intact. Multi-user hosts only, low severity; mutual exclusion with old code is unchanged in the normal case. Not in `Files:`. |
| C-N7 non-git half (`.gitignore` ignored in non-git mode) | Enhancement; only the git-mode half is a gap. |
| C-IC-b prohibition-word evasion | Heuristic limit of the prefilter, not a regression. |
| D-D19 minor: mixed-ending and lone-CR files get one LF insert | Cosmetic; no data loss. |
| C-F11, C-F6/F8/F10, D-D5 | Belong to other batches; not in this plan. |

No row is already fixed on main at 510331b2 (each location was re-read in this worktree).

## Rollback Plan
`/rollback` to the `ck-checkpoint/<epoch>` tag taken before the first edit, or `git revert` a single step's commit (one concern each). Step 0 is a pure move: reverting it last restores the single-file layout. Steps 11-12 change only tests.

## Risk Assessment
- **High:** none. All changes are advisory scripts, a doctor scanner and fleet tooling; no hook, settings or security-layer file.
- **Medium:** Step 9 can surface real conflicts in `.claude/commands/*.md`: allow-list only reviewed false positives, stop and ask otherwise. Step 0's sibling import: `src-no-test.py`, `test_review_risk.py:130` and the two temp-copy sites in `test_src_no_test_hook.py:23` / `test_src_no_test_mutants.py:23` load the script by path; the copy sites now copy the sibling too; verified by running them. A fleet test that leaks to the real `~/IdeaProjects` would be dangerous: the subprocess plus HOME/TMPDIR plus the driver assertion on `fs.ROOT` prevent it. Step 6 changes the exit code of a crashed run to 1 (was an uncaught traceback, also non-zero) and moves about 110 lines.
- **Low:** rename semantics in Step 1 (both paths listed; `src-no-test` reports 2 files for a one-file rename, pinned by a test).
- **UNVERIFIED:** Phase 0 prior searches and `ck decide match` not run; the audit probe scripts were not read; whether `.claude/commands/*.md` produces any scanner hit; whether any existing test pins the cwd-state fallback (`grep -n "CLAUDE_PROJECT_DIR" tests/test_review*.py` before Step 4); GOD-NODE check via `project-graph.py` not run (no shell).

## Code Quality
- `review_risk_input.py` — single responsibility: read changed paths and added lines from git, or paths from a plan's `Files:`.
- `_fleet_fake_fleet.py`, `_review_risk_helpers.py` — shared test setup only.
- New cases are added by: a rule row in `instruction_conflicts.json`; a stack row in `CHECKLIST_LINE`; no if/elif edits.
- Limits: new functions stay at or under 50 lines, complexity 10, 5 params, nesting 4. The bare-`Files:` parser is its own small function. Over-limit functions touched: `fleet-sync.py` loop body (about 120 lines, pre-existing) is moved unchanged into `_sync_project` in Step 6; splitting it into B1-B4 helpers is a separate refactor, justified as out of scope here. `project-map.py` (over 300 lines already) grows by about 6 lines, grandfathered.
