# Plan: ce2-scripts (batch S of the CE audit follow-up, sections 3-6)

Status: revised after review round 1 (3 Majors fixed). Nothing executed. Next step: Step 1 (tests first).
Branch: fix/ce2-scripts (from origin/main 755b0cd5). Worktree: claudekit-ce2-scripts.
Source: `.claude/plans/audit-ce-additions-2026-12-15.md` section 3 (lines 84-85) in the owner checkout; repros under `.claude/plans/audit-ce-evidence/{C,D,E}/` there.

Steps (what to read first, in this worktree):
- Step 1 tests (new file) ........ read `tests/changelog_tree.py:1-36`, `tests/test_changelog_release.py:1-20`
- Step 2 build-changelog.py ...... `scripts/build-changelog.py:20, 36-62, 65-90, 161-178, 201-209, 228-237, 252-268`
- Step 3 ck decide match tests ... `tests/test_decisions.py:127-161`
- Step 4 ck decide match fix ..... `src/claudekit/cli/main.py:2535-2546, 3339-3357`
- Step 5 changelog fragment
- Step 6 validation + mutants

Tier: 3 (conservative: `.claude/plan-gate.globs` does not exist in this tree, so per `.claude/hooks/plan-lib.sh:10` every non-allow-listed source path is Tier 3; `scripts/build-changelog.py` and `src/claudekit/cli/main.py` are source). No security package, no hook, no settings, no install.sh, no schema.

Files:
  `scripts/build-changelog.py`
  `tests/test_changelog_hardening.py`
  `src/claudekit/cli/main.py`
  `tests/test_decisions.py`
  `changelog.d/ce2-scripts.md`

Not in Files (by design): this plan file (approval binds to its bytes; no step edits it); `.ai/CHANGELOG_AI.md` and `.ai/SESSION_STATE.md` (the coordinator updates them once for all batches); `scripts/gen-plan-index.py`, `tests/test_plan_index.py` (D-D13b: owner picked option A, no code). No file owned by the hooks / install.sh / session-start / review-risk / guards batches is touched.

## Agreed rules checked
`ck decide match` run by the coordinator for this batch's topics (changelog, decide, build-changelog): no project rule matched; only G-027 (general session-goal flow) on one query, which this plan does not contradict. Hook-injected ids: G-041, G-042, G-043, G-034 not touched (no Java tests, no UI, no games); G-036 (independent work in parallel) applies: Steps 1-2 and 3-4 are independent pairs; G-040 (scaffold lint/CI first) not touched, existing repo. No contradiction.

## Phase 0: design precheck and prior searches
Model: `build-changelog.py` is a pure-ish pipeline `parse` (one fragment, bytes -> Fragment or errors) -> `load` (folder) -> `merge` (text + fragments -> text) -> `write_atomic`; `main` is the only place that knows `--root`. Value for C-N10 / E-C1 / E-C2 / D-D14 sits in exactly that one file (`parse`, `_body_errors`, `_place`, `main`, `_release`, `write_atomic`); the tests are `tests/test_changelog_check.py`, `test_changelog_release.py`, helper `tests/changelog_tree.py`. E-F2 sits in `src/claudekit/cli/main.py` (`cmd_decide` match branch and the `decide` subparser), not in `decisions.py` (`match()` there takes a string and is fine). D-D13b sits in `scripts/gen-plan-index.py:119-158` and is a policy question, not a bug (owner picked write-up only). The model covers every file that carries value.
Prior searches (run by the coordinator, final): `rejections search build-changelog` no match (silence = unknown); `knowledge-ledger search build-changelog` 2 hits, both the unrelated `reflection-8e1ccdb77537` (read-dedupe topic; it does not mention changelog); `rejections search "decide match"` hit `e2e-lane-a` (unrelated lane plan). No prior applies; nothing validated, nothing assumed.

## Scope
In: C-N10 (a)(b), E-C1 = C-N10(c) NUL byte, E-C2 nonexistent `--root`, D-D14 read-only / symlinked / hard-linked CHANGELOG.md on `--release` (refuse), E-F2 `ck decide match` one word only.
Written up, no code: D-D13b (owner answer A, see Owner decisions).
Out: hardlink handling beyond a refusal, Windows paths, the same checks for `--released` content (it reads names only).

## E-D1..E-D5 stale docs: ownership (checked in this worktree)
- E-D1 `docs/HOOKS.md:148` and E-D3 `hooks/README.md:182`: batch H's files, left to H.
- E-D2 `.ai/BACKLOG.md:38`: already reads "PR #154 (merged, wired as a Stop entry)"; `dod-stop-gate.py` has no "UNWIRED" text. Nothing left to edit (the `dod-stop-gate.py` part would be H's anyway).
- E-D4 `changelog.d/ce-docs-round2.md:2`: already says only git-workflow carries the loop and finishing-a-development-branch "points to it". Nothing to edit.
- E-D5 `plan-ce-known-red.md:25`: already cites `.ai/SESSION_STATE.md:1023`, the audit's corrected line. Nothing to edit.
Result: no E-D row adds a file to this batch; the coordinator notes in the ledger that E-D2/E-D4/E-D5 were already fixed at base 755b0cd5.

## Rows
Each root cause was re-grepped in this worktree; line numbers are current.

### C-N10(a) section titles match case-sensitively (REPRODUCES by reading)
- Where: `scripts/build-changelog.py:164` `same = [s for s in sections if s[0] == frag.title]`. `_unreleased` (line 139) stores the heading text verbatim.
- Cause: exact string equality, so `### fixed` finds no `### Fixed` section and `_place` takes the else branch (lines 176-178), creating a second section.
- Fix: compare `s[0].casefold() == frag.title.casefold()` on line 164. Nothing else changes: `pool`, the SKIP check and the repeat WARNING already derive from `same`. A genuinely new title keeps the fragment's own spelling (line 178 uses `frag.title`).
- Test: `test_lowercase_title_joins_the_existing_section`, `test_titles_differing_only_in_case_share_one_new_section`.

### C-N10(b) blank line inside an indented code fence rejected (REPRODUCES by reading)
- Where: `scripts/build-changelog.py:50-51` blank line always appends "blank line inside the body"; fences are only counted (line 53), no state.
- Cause: `_body_errors` does not know whether it is inside a fence when it meets a blank line.
- Fix: track `in_fence` (toggle on every indented fence line, same lines as today's `fences += _is_fence(line)`); on a blank line append the error only when `not in_fence`. Keep the closing `if in_fence: errors.append("unbalanced code fence")` in place of `fences % 2` (same truth). Trailing blank lines are already stripped by `parse` (lines 75-76), so a fence left open at the end still reports as unbalanced.
- Merge side needs no change: `_unreleased` toggles on `line.strip().startswith("```")` (lines 122, 133), `_contains` compares lists with `""` entries, `_last_content` skips blanks only when choosing the insert point.
- Tests: `test_blank_line_inside_an_indented_fence_is_accepted_and_released`, `test_blank_line_after_the_fence_closes_is_still_rejected`, `test_a_fence_left_open_around_a_blank_line_is_unbalanced`, `test_a_released_fence_with_a_blank_line_is_skipped_on_rerun`.

### E-C1 + C-N10(c) NUL byte accepted and written on `--release` (REPRODUCED in `main/replay.md:34`)
- Where: `scripts/build-changelog.py:65-74` (`parse` decodes UTF-8, then only checks `\r`).
- Cause: UTF-8 permits U+0000 and the other C0 controls; nothing rejects them, `write_atomic` (line 205) writes them into CHANGELOG.md.
- Fix: new constant beside `NAME_RE` (line 20): `CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")` (tab, LF, CR stay allowed; CR is already handled on 72-73). In `parse`, after the CR check (line 73): `m = CONTROL_RE.search(text)`; if found return `None, [f"control character U+{ord(m.group()):04X} on line {text.count(chr(10), 0, m.start()) + 1}"]`. Checked on the whole text before splitting, so it also covers titles. The real `changelog.d/*.md` has no control character (grep `[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]` over `changelog.d/`: 0 matches), so CI `--check` stays green.
- Tests: `test_control_characters_are_refused` (parametrized NUL, BEL, ESC, VT, DEL), `test_a_nul_fragment_is_never_released`, `test_tab_and_non_ascii_text_stay_accepted`.

### E-C2 nonexistent `--root` returns rc 0 (REPRODUCES by reading)
- Where: `main`, `scripts/build-changelog.py:254-268`. `load` (97-98) and `_released` (219) treat a missing folder as "nothing", correct for a real root without `changelog.d/`, wrong for a root that does not exist.
- Fix: after `parse_args` (line 258) add `if not args.root.is_dir(): parser.error(f"--root {args.root} is not a directory")` (exit 2, matches the module docstring "2 usage error"). A real directory without `changelog.d/` still passes, so `test_missing_folder_passes` (`tests/test_changelog_check.py:62`) and the `--released` case at line 71-73 stay green. The audit's wider idea (error when `changelog.d` is missing) is NOT adopted: it would contradict those two existing tests and break CI in trees that have no fragments.
- Tests: `test_nonexistent_root_is_a_usage_error` (parametrized `--check`, `--release`, `--released`; expects `SystemExit` code 2 and the path in stderr), `test_a_file_as_root_is_a_usage_error`.

### D-D14 `--release` replaces a read-only or symlinked CHANGELOG.md (REPRODUCES by reading; `os.replace` at line 206). Owner: REFUSE.
- Where: `write_atomic` lines 201-209, called from `_release` line 235.
- Cause: `os.replace(tmp, path)` swaps the directory entry, so a symlink becomes a regular file, a hard link is cut, a 0444 file is replaced by a default-mode file (and a 0640 file silently becomes 0644).
- Fix (refuse, never write through): in `_release`, inside the existing `try` and before `merge` on line 234, call a new helper `_refuse_unsafe_target(target)` that raises `ChangelogError` when `target.is_symlink()` ("CHANGELOG.md is a symlink; refusing to replace it"), when the owner write bits are clear (`not (target.stat().st_mode & 0o200)`; "CHANGELOG.md is read-only; refusing to replace it", mode bits not `os.access` so the check is the same for root), or when `target.stat().st_nlink > 1` ("CHANGELOG.md has several hard links; refusing to replace it"). A missing file is left to the existing `read_bytes` OSError path (test `missing`, `test_changelog_release.py:88-99`). The handler on line 236 already prints one ERROR, returns 1 and leaves every fragment in place. In `write_atomic`, after writing `tmp` and before `os.replace`, `shutil.copymode(path, tmp)` when `path` exists, so the writable case keeps its mode (add `import shutil`). The replace-failure test (`tests/test_changelog_release.py:59-67`) still holds: copymode runs on a temp file that the except branch unlinks.
- Tests: `test_read_only_changelog_is_refused_and_untouched`, `test_symlinked_changelog_is_refused_and_untouched`, `test_hard_linked_changelog_is_refused_and_untouched`, `test_a_release_keeps_the_changelog_mode`.

### E-F2 `ck decide match` takes one word only (REPRODUCES by reading)
- Where: `src/claudekit/cli/main.py:3342` `p.add_argument("id", nargs="?")`, used at 2536 `text = args.text or args.id or ""`. `ck decide match merge main` leaves `main` unrecognized, argparse exits 2; the only working forms are one quoted argument or `--text`. (The earlier #116 fix, `tests/test_decisions.py:140-145`, covers exactly one positional.)
- Fix: add `p.add_argument("words", nargs="*", help="match: more text words (joined with the first)")` right after `id` (line 3342). In the match branch (2535-2541): `text = args.text or " ".join(w for w in [args.id, *args.words] if w)`; `--text` still wins exactly as today. In `cmd_decide`, before the `try` (line 2515), when `args.words and args.action != "match"` do `err(f"decide {args.action}: unexpected extra argument(s): {' '.join(args.words)}"); return 1` so `supersede/drop/note` never swallow stray words silently (previously argparse exit 2).
- Known argparse quirk: positionals are consumed in one chunk, so words must follow the id directly (`drop D-001 stray --reason x`), and `ck decide match --path x.py merge main` (a flag BEFORE the words) may not bind the words on py3.9 (UNVERIFIED, no shell here). Step 4 checks it and records the result in the PR body, not in this plan. Either outcome is acceptable: if it fails, the supported forms are words directly after `match` (flags before `match` or after the words), and the skill text already uses `--text "<words>"`. Do not add `parse_intermixed_args` (changes every subcommand).
- Tests: `test_cli_match_takes_several_unquoted_words`, `test_cli_match_words_then_json_flag`, `test_cli_extra_words_are_refused_for_other_actions`.

### D-D13b ce-* plans stay "open" without a Plan-Id trailer: WRITE-UP ONLY (owner answer A)
- Where: `scripts/gen-plan-index.py:119-137` (`executed_slugs` reads `Plan-Id:` trailers from `git log --format=%B`), `155-158` (`classify`), `plan_files` 140-147. The 40 `plan-ce-*.md` files under `.claude/plans/` have no trailer commit, so all are `open`.
- Cause: not a script defect. By design the state is "derived from committed evidence" (header text, lines 104-110) and two tests pin it: `tests/test_plan_index.py:79` (an approval record does not change the state) and `:93` (a commit without the trailer is not executed). The gap is the convention: `.ai/CHECKLISTS.md:14` asks for `Plan-Id:` per commit, nothing enforces it, and the ce-* PRs landed without it. History cannot be amended by this batch.
- Handling: no code, no step. The row goes in the PR body / ledger as "written up".

## Owner decisions (answered 2026-12-16)
1. D-D13b: option A. Change nothing in code; keep "executed = a `Plan-Id:` trailer"; future PR bodies carry `Plan-Id: ce-<slug>` (a squash or merge commit copies it into `git log`); past ce-* plans stay `open` (the index is a local gitignored file, `gen-plan-index.py:104`, so the cost is cosmetic). Options B (infer from merge subjects) and C (header `Status: MERGED`) rejected; no steps or Files for them.
2. D-D14: refuse a read-only, symlinked or hard-linked CHANGELOG.md (planned as written); follow-the-symlink rejected.

## Implementation Steps

### Step 0 (prerequisite)
Confirm `git -C . rev-parse --abbrev-ref HEAD` is `fix/ce2-scripts`. (Rule and prior checks are already recorded above; nothing to paste anywhere.)

### Step 1: failing tests for build-changelog
File: `tests/test_changelog_hardening.py` (new, <200 lines, stdlib + pytest, imports `from changelog_tree import BASE, make_tree, run`; local `_text(root)` helper). Run with `python3 -m pytest tests/test_changelog_hardening.py -q` via `ck-bg` against the unmodified script. Expected outcome: every test is red EXCEPT three guard tests that pin behaviour which must not change and are green before and after: `test_blank_line_after_the_fence_closes_is_still_rejected`, `test_a_fence_left_open_around_a_blank_line_is_unbalanced`, `test_tab_and_non_ascii_text_stay_accepted`. If any other test is green on the old script, the test does not detect its bug: tighten it before Step 2. Put the red/green list in the PR body. Concrete assertions:
- `test_lowercase_title_joins_the_existing_section`: `make_tree(tmp_path, one="### fixed\n- Fixed: lower\n")`, `run(root, "--release") == 0`; `"- Fixed: old one\n- Fixed: lower\n" in text` and `"### fixed" not in text`.
- `test_titles_differing_only_in_case_share_one_new_section`: `a_one="### Brand\n- a\n"`, `b_two="### BRAND\n- b\n"`; release rc 0; `text.count("### Brand\n- a\n- b\n") == 1` and `"### BRAND" not in text`.
- `test_blank_line_inside_an_indented_fence_is_accepted_and_released`: body `"### T\n- a\n  ```\n  x\n\n  y\n  ```\n"`; `run(root, "--check") == 0`; `run(root, "--release") == 0`; `"  ```\n  x\n\n  y\n  ```\n" in text`.
- `test_blank_line_after_the_fence_closes_is_still_rejected` (guard): `"### T\n- a\n  ```\n  x\n  ```\n\n- b\n"` -> `--check` 1, stderr contains `blank line inside the body`.
- `test_a_fence_left_open_around_a_blank_line_is_unbalanced` (guard): `"### T\n- a\n  ```\n\n  x\n"` -> rc 1, stderr contains `unbalanced code fence`.
- `test_a_released_fence_with_a_blank_line_is_skipped_on_rerun`: release, write the same file back, release again, stdout contains `SKIP one.md: already in [Unreleased]`, text unchanged after the second run.
- `test_control_characters_are_refused` parametrized `["\x00", "\x07", "\x1b", "\x0b", "\x7f"]`: fragment `f"### T\n- a{ch}b\n"` as bytes; `--check` rc 1; stderr contains the file name and `control character U+` plus the 4-hex code of the character and `line 2`.
- `test_a_nul_fragment_is_never_released`: NUL fragment; `--release` rc 1; `(root/"CHANGELOG.md").read_bytes() == BASE.encode()`; `b"\x00" not in` the bytes; fragment file still present.
- `test_tab_and_non_ascii_text_stay_accepted` (guard): `"### T\n- a\tb café\n"` -> `--check` rc 0.
- `test_nonexistent_root_is_a_usage_error` parametrized over the three modes: `pytest.raises(SystemExit)` with `.value.code == 2` around `load_script().main(["--root", str(tmp_path / "nope"), mode])`; `capsys.readouterr().err` contains `nope`.
- `test_a_file_as_root_is_a_usage_error`: root is a regular file -> `SystemExit` 2.
- `test_read_only_changelog_is_refused_and_untouched`: `make_tree`; `os.chmod(root/"CHANGELOG.md", 0o444)`; frag present; release rc 1; stderr contains `read-only`; bytes equal `BASE`; `stat.S_IMODE(mode) == 0o444`; `one.md` still in the folder.
- `test_symlinked_changelog_is_refused_and_untouched`: `make_tree(tmp_path, None, one=...)`; real file `tmp_path/"real.md"` = BASE; `(root/"CHANGELOG.md").symlink_to(real)`; release rc 1; `(root/"CHANGELOG.md").is_symlink()`; real bytes equal BASE; stderr contains `symlink`.
- `test_hard_linked_changelog_is_refused_and_untouched`: `os.link(root/"CHANGELOG.md", tmp_path/"twin.md")`; release rc 1; twin bytes equal BASE; stderr contains `hard link`.
- `test_a_release_keeps_the_changelog_mode`: `os.chmod(..., 0o640)`; release rc 0; `stat.S_IMODE(os.stat(...).st_mode) == 0o640` and text changed (old: the umask default, 0o644 under the usual umask; set `os.umask(0o022)` for the test and restore it in `finally`).

### Step 2: fix scripts/build-changelog.py (Step 1 goes green)
Edits, in this order so line numbers above stay valid until each is made: (1) line 20 add `CONTROL_RE`; (2) `parse`: control-character check after line 73; (3) `_body_errors` lines 40-62: `in_fence` state, blank-line rule, final unbalanced check; (4) `_place` line 164 casefold; (5) `write_atomic` `shutil.copymode` + `import shutil` (line 12 block); (6) new `_refuse_unsafe_target` above `_release`, called inside the `try` of `_release`; (7) `main`: root check after line 258. Update the module docstring (lines 2-9) with one line: `--root must be an existing directory (exit 2 otherwise)`. Stdlib only, py3.9-safe (no `|` unions, no `match` statements).
Done when: `python3 -m pytest tests/test_changelog_hardening.py tests/test_changelog_check.py tests/test_changelog_release.py -q` green.

### Step 3: failing tests for ck decide match (parallel with Step 1)
File: `tests/test_decisions.py` (161 lines now; add about 25, stays under 200), after line 161, reusing `_cli_store` (rule keyworded `merge`):
- `test_cli_match_takes_several_unquoted_words`: argv `[*base, "match", "main", "merge"]`; `m.main() == 0`; `D-001` in stdout. Old: argparse `SystemExit(2)` on the second word (the hit comes from the SECOND word, so a fix that only keeps the first word still fails).
- `test_cli_match_words_then_json_flag`: argv `[*base, "match", "main", "merge", "--json"]`; `json.loads(out)[0]["id"] == "D-001"`.
- `test_cli_extra_words_are_refused_for_other_actions`: argv `[*base, "drop", "D-001", "stray", "--reason", "x"]` (the stray word directly after the id, then the required `--reason`, so the ONLY thing standing between the call and a successful drop is the new guard; `drop` without `--reason` already raises at `decisions.py:254`, which would hide a guard that lacks `return 1`); `m.main() == 1`; stderr contains `unexpected extra argument`; then `ck decide list` output still shows `D-001\tactive` (rule not dropped). A guard that prints the message but forgets `return 1` falls through to a successful drop (rc 0, rule dropped) and fails this test on all three assertions.
Done when: all three red on the unmodified `main.py` (old: argparse `SystemExit(2)` on the extra word).

### Step 4: fix src/claudekit/cli/main.py
Add the `words` positional (line 3342), the join in the match branch (2536) and the guard before the `try` (2515), as in the E-F2 row. Check the flag-before-words order once (`match --path x merge main`) and record the outcome (works / documented limitation) in the PR body, not in this plan. `grep -n "args.words\|args.id" src/claudekit/cli/main.py` to confirm no other decide code reads a conflicting name.
Done when: `python3 -m pytest tests/test_decisions.py -q` green, including the existing `test_cli_match_positional_text`, `..._without_text_or_path_fails_loudly`, `..._flag_text_unchanged`.

### Step 5: changelog fragment
`changelog.d/ce2-scripts.md` (name matches `[a-z0-9][a-z0-9-]*.md`), format per `changelog.d/changelog-fragments.md`: `### Fixed` and bullets, each starting `Fixed:` / `Changed:`: build-changelog matches section titles case-insensitively and accepts a blank line inside an indented code fence; refuses control characters (NUL etc.) in a fragment; exits 2 on a nonexistent or non-directory `--root`; `--release` refuses a read-only, symlinked or hard-linked CHANGELOG.md and keeps the file mode; `ck decide match a b c` takes unquoted words. The `.ai/` notes are the coordinator's, written once for all batches (not a step here).
Done when: `python3 scripts/build-changelog.py --check` prints OK for the real tree.

### Step 6: validation and mutant proof
Targeted (via `ck-bg`): `python3 -m pytest tests/test_changelog_hardening.py tests/test_changelog_check.py tests/test_changelog_release.py tests/test_decisions.py tests/test_plan_index.py -q`.
Gates: `ruff check src/ tests/ scripts/ .claude/operations/scripts/`; `mypy`; `python3 scripts/build-changelog.py --check`; `python3 scripts/gen-docs.py --check`; `python3 scripts/check-context-floor.py --check`; `python3 scripts/gen-plan-index.py --check`. Full suite once in the main session: `python3 -m pytest tests/ -q`.
Mutants (revert one fix at a time in a scratch copy or by `git stash` of the single hunk, confirm the named test goes red, restore): drop `.casefold()` -> `test_lowercase_title_joins_the_existing_section`; make blank-in-fence always an error -> `..._accepted_and_released`; drop `CONTROL_RE` check -> `test_control_characters_are_refused`; drop the root check -> `test_nonexistent_root_...`; drop `_refuse_unsafe_target` -> the three refusal tests; drop `copymode` -> `test_a_release_keeps_the_changelog_mode`; drop `*args.words` join (keep only `args.id`) -> `test_cli_match_takes_several_unquoted_words`; **guard mutant**: keep the `err(...)` line of the extra-words guard but delete its `return 1` -> `test_cli_extra_words_are_refused_for_other_actions` must go red (rc 0, rule dropped); also delete the whole guard -> same test red. Record each in the commit body.

## Testing Strategy
Behavioural: every test calls `load_script().main([...])` or `ck`'s `main()` and asserts return code, stderr text, and the bytes of CHANGELOG.md. Old behaviour is stated per test above; the three guard tests are the only ones expected green on the old code. Existing tests that must stay green unchanged: `test_changelog_check.py` (all, notably `blank_inside`, `unbalanced_fence`, `test_missing_folder_passes`), `test_changelog_release.py` (all, notably `test_failed_replace_...` and `test_a_refused_release_changes_nothing`), `test_decisions.py:140-161`, `test_plan_index.py` (untouched).

## Rollback
Single branch, no release. `git revert` the batch commit(s), or drop the branch; the fragment goes with it. No data or state migration; a CHANGELOG.md written by a fixed `--release` is an ordinary file.

## Risk Assessment
- Stricter `--check` (control chars, root) can only fail CI on bad input; verified no existing fragment trips it (grep 0 matches). `release.yml:40` runs `--released` from the repo root, which exists.
- Refusing hard-linked CHANGELOG.md: a checkout whose CHANGELOG.md has `st_nlink > 1` (rare, some overlay/copy-on-write setups) would now fail `--release` with a clear message. UNVERIFIED on the owner's filesystems; the owner has accepted refuse for D-D14, and this one branch can be dropped later if it bites.
- argparse positional quirk for `ck decide match` with flags before the words is UNVERIFIED (Step 4 checks it, outcome goes in the PR body).
- Blast radius: `scripts/build-changelog.py` and `src/claudekit/cli/main.py` are not known hub files (project graph not queried); `main.py` is the CLI entry, so run the decide tests plus a `ck decide match a b` smoke; no other subcommand code is touched.
- D-D13b is written up only (owner answer A); no file in this batch changes for it.

## Code Quality
Minimal diffs, stdlib only, py3.9, no module-level mutable state (one compiled regex constant), no file near the 300-line source / 200-line test limits (`build-changelog.py` 273 lines now, grows by about 30: watch it; if it passes 300, move the three refusal helpers into a sibling `scripts/` module only after owner OK, otherwise keep). New test file groups by job (hardening) so existing test files stay small.
