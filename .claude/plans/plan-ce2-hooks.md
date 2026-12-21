# Plan: ce2-hooks (batch H: rows A-F6, A-F7, A-F12, A-F19, A-F28, plus stale-docs rows E-D1..E-D3)

Status: ready for review
Tier: 3 (hook scripts under `.claude/hooks/` and `src/claudekit/profiles.py` are Tier 3 source)
Plan-Id: ce2-hooks
Branch: fix/ce2-hooks (worktree claudekit-ce2-hooks, from origin/main 755b0cd5)

Files:
  `.claude/hooks/read-dedupe.py`
  `.claude/hooks/dod-stop-gate.py`
  `.claude/hooks/dod_cmd.py`
  `.claude/hooks/loop-detect.py`
  `src/claudekit/profiles.py`
  `.claude/profiles/minimal/profile.json`
  `tests/read_dedupe_helpers.py`
  `tests/test_dod_stop_gate_mutants.py`
  `tests/test_read_dedupe_ce2.py`
  `tests/test_hook_profile_ce2.py`
  `tests/test_dod_stop_gate_ce2.py`
  `tests/test_loop_detect_ce2.py`
  `docs/HOOKS.md`
  `.claude/hooks/README.md`
  `.ai/HOOKS.md`
  `changelog.d/fix-ce2-hooks.md`

## Owner decisions (answered 2026-12-16)
All five picks are the recommended ones; no step waits on the owner.
1. A-F6: option A. dod-stop-gate counts Bash writes to NAMED code files as edits (Step 5); read-dedupe resets a file's count when its mtime/size changed since the last Read (Step 2). No registration change (`settings.json` and `dispatch-registry.json` untouched).
2. A-F7: `ECC_HOOK_PROFILE=minimal` silences read-dedupe; it joins `GUARDED_HOOKS` with `minimal` = `off` (Step 3).
3. A-F19: re-advise a persisting loop every 6 calls, at most 3 advices per key in total (the first plus 2 repeats) (Step 6).
4. A-F28: deny-list of explicit false forms (Step 4).
5. A-F12 for loop-detect (id hash plus prune of `.claude/runtime/loop-detect-*.json`): NO. Written up below, no step, no Files.

## Agreed rules checked
`ck decide match` (run by the main session, results final): no project rule matched this batch's topics (`read-dedupe dod-stop-gate loop-detect`); only G-027 (all owner work runs as a session goal) matched on one query. It is a flow rule and this plan does not touch it, so there is no contradiction. G-040 (test files under 200 lines, split by job, shared setup in a helper, one helper for repeated checks) is followed: the new tests go in four new files and the existing helper is extended. Also followed: bash-3.2-safe (no shell file touched), stdlib-only py3.9, hard rule 2 (the dod gate keeps failing OPEN by owner decision 1, `dod-stop-gate.py:12-14`), settings/hook-registration edits are owner-only (no step edits `settings.json` or `dispatch-registry.json`).

Prior searches (`review-record.py rejections search`, `knowledge-ledger.py search`, output in the coordinator scratchpad `priors.txt`): `dod-stop-gate`, `loop-detect`, `stop_hook_active`: no rejection and no ledger match. `read-dedupe`: no rejection; two ledger hits, both `reflection-8e1ccdb77537.md`, matched only on the token "read" (the file contains no read-dedupe text, re-read for this plan), so unrelated. Silence is not evidence; the design below was derived from the code, not from the priors.

## Phase 0: design precheck
Model: each of the three hooks is a leaf script that reads one JSON payload on stdin and decides locally. read-dedupe keeps per-session state in `.claude/hooks/.state/read-dedupe-<session>.json`; loop-detect in `.claude/runtime/loop-detect-<session>.json`; dod-stop-gate keeps none and re-derives everything from the transcript tail. Profile semantics live in two places that must agree: the hook's own `ECC_HOOK_PROFILE` guard and `profiles.GUARDED_HOOKS` plus the profile rows (`src/claudekit/profiles.py:58-77`, `.claude/profiles/minimal/profile.json`); `check_declarations` (profiles.py:523-558, run by `ck doctor` and `tests/test_profiles.py:98`) reds when they disagree, and `tests/test_profiles.py:103-117` reds when a hook grows a guard that `GUARDED_HOOKS` does not list. So A-F7 value sits in four files, not one: the hook, `profiles.py`, `minimal/profile.json` and the read-dedupe test helper (which copies the ambient environment, `tests/read_dedupe_helpers.py:17`, so an ambient `ECC_HOOK_PROFILE=minimal` would silence every existing read-dedupe test once the guard lands). The two other places that carry the hook's registration, `.claude/settings.json:211` and `.claude/hooks/dispatch-registry.json:93`, are owner-only; with owner pick 1A nothing needs them. Existing tests pin old source text and behaviour (`tests/test_dod_stop_gate_mutants.py:39`, `tests/test_loop_detect.py:45-60`); they are in the plan where they change.

The only written source for the five rows is the one-line summary at `claudekit/.claude/plans/audit-ce-additions-2026-12-15.md:81`; expected behaviour for A-F6, A-F19, A-F28 was settled by the owner decisions above.

## Overview and per-row verdicts

| Row | Reproduces now (by reading) | Verdict |
|---|---|---|
| A-F6 | Yes. dod-stop-gate: `_edit_path` (dod-stop-gate.py:80-88) accepts only `Edit/Write/MultiEdit/NotebookEdit`; a `sed -i x.py`, `cat > x.py`, `tee x.py` or `cp a.py b.py` Bash call is never an edit, so no verification is demanded. read-dedupe: `_classify` (read-dedupe.py:182-196) ignores Bash, and settings.json:211 does not route Bash to it, so a file changed by Bash keeps its stale rows and triggers a false "read N times with no edit between" hint | Fix, both hooks, no registration change |
| A-F7 | Yes. `main` (read-dedupe.py:224-241) never reads `ECC_HOOK_PROFILE`; `read-dedupe` is absent from `GUARDED_HOOKS` (profiles.py:58-77), so `ck profile` cannot describe it and `minimal` does not silence it | Fix |
| A-F12 | Yes, both halves. `_safe` (read-dedupe.py:35-37) drops every character outside `[A-Za-z0-9_.-]` and cuts at 64, so ids `a/b`, `a b`, `ab` share one state file, and two ids with the same first 64 safe characters collide. State files in `.state/` are never deleted (no `unlink`/`remove` in the file) | Fix both halves |
| A-F19 | Yes. `_step` (loop-detect.py:80-86): `key not in state["advised"]` at :83 means a key is advised once and never again, however long the loop continues | Fix |
| A-F28 | Yes. dod-stop-gate.py:154 `payload.get("stop_hook_active") or payload.get("stopHookActive")` is plain truthiness, so the string `"false"` (and `"0"`) counts as active and the gate allows the stop silently | Fix with a deny-list |
| E-D1 | The cited cell (`docs/HOOKS.md:148`, retry gate "unwired") is already corrected on this base: it reads "via dispatch (registry row)", and `dispatch-registry.json:62` has the blocking row under `PreToolUse` (the `settings.json:93` `dispatch.sh PreToolUse` entry has matcher `""`, so Agent/Task reach it). The same stale claim survives at `.ai/HOOKS.md:66` ("ships UNWIRED (owner adds the dispatch-registry row)") | Fix `.ai/HOOKS.md:66` (Step 7); docs/HOOKS.md:148 needs no edit |
| E-D2 | `dod-stop-gate.py:14` already reads "Wired as a direct Stop entry in settings.json; see README.md"; `settings.json:386` carries the entry | Already fixed; the docstring is edited anyway in Steps 4-5 and keeps that sentence |
| E-D3 | `.claude/hooks/README.md:181-183` already states the dispatch row under Stop (`dispatch-registry.json:115`, advisory) and the direct Stop entry (`settings.json:386`); "no dispatch row" no longer occurs | Already fixed; no edit |

## Scope
In: the five rows in the three named hooks, `dod_cmd.py` (the hooks-dir helper module `dod-stop-gate.py` already imports, `dod-stop-gate.py:24-25`), the profile declaration for read-dedupe, their tests, three doc spots (docs/HOOKS.md, hooks README, .ai/HOOKS.md), a changelog fragment.

Not built (write-up for the PR body and the coordinator, no step, no Files):
- A-F12 for loop-detect: `_state_path` (loop-detect.py:31-34) has the same id-collision shape (every bad character becomes `_`, cut at 64) and `.claude/runtime/loop-detect-*.json` is never pruned. Owner decision 5: NO.
- `panel-format-check.py:53` and `reflection-gate.py:566,733` use the same `stop_hook_active` truthiness as A-F28 and are not in this batch's file list. The owner's answer covered dod-stop-gate only, so they stay unchanged; the coordinator or owner assigns them (a shared helper would be reused).
- Lock sidecars: `atomic_io._lock_path` (`.claude/operations/scripts/atomic_io.py:79-83`) puts `ck-lock-<digest>` in the system temp dir, not under `.state/`, so the prune cannot and should not touch them.
- Bash commands that change files without naming a path (`git checkout/stash/apply/pull`, `patch`, a script run by name) cannot be mapped to a code path; dod-stop-gate does not count them as edits. read-dedupe's mtime check (Step 2) does see their effect on any file it later re-reads.
- Widening the read-dedupe matcher (`settings.json:211`, `dispatch-registry.json:93`) to include `Bash`: not chosen (owner pick 1A).
- `changelog.d/ce-dod-stop.md:2` and `changelog.d/ce-dod-require-pass.md:2` still say "unwired" for dod-stop-gate. They are released-history fragments in other batches' territory; reported, not edited.
- No panel/reviewer review log exists for this batch yet, so there are no Majors to address; the plan was written against the earlier planner's findings only.

## Prerequisites
Worktree on fix/ce2-hooks. Plan reviewed >= 90 and recorded before any hook edit (plan-gate). Targeted tests run on the Pro via `ck-bg`; the full suite once, in the main session. Force `ECC_HOOK_PROFILE` explicitly in every new test (CLAUDE.md "Test").

## Implementation steps (red-first: write each test, see it fail on the old code, then fix)

### Step 0 - test helper isolation
File: tests/read_dedupe_helpers.py, `run_hook` at :13-22. After `full_env.pop("CK_NO_READ_DEDUPE", None)` (:18) add `full_env["ECC_HOOK_PROFILE"] = "standard"` so a test run from a shell with `ECC_HOOK_PROFILE=minimal` still exercises the hook; `env=` overrides still win (:20). The new tests build their payloads with `json.dumps` directly, so no other helper is added.
Done when: `python3 -m pytest tests/test_read_dedupe*.py -q` is green with `ECC_HOOK_PROFILE=minimal` exported in the shell, after Step 3 too.

### Step 1 - A-F12: collision-free session ids and pruned state
Step files: .claude/hooks/read-dedupe.py.
1. `_safe` (:35-37): compute `text` exactly as today; when the original `str(value or "")` is non-empty and `text != str(value or "")` (a character was dropped or the id was cut), return `text[:64] + "-" + hashlib.sha256(str(value).encode("utf-8")).hexdigest()[:8]`. Ids made only of `[A-Za-z0-9_.-]` and at most 64 long keep their exact current file name (existing state files, `tests/test_install_gitignore_state.py:16` and the mutant at `tests/test_read_dedupe_mutants.py:67` stay valid; the `main` line `session = _safe(payload.get("session_id"))` at :234 is unchanged). Add `import hashlib`. Empty/None still gives `nosession`.
2. Prune: new `_prune(state_dir, keep)` called from `main` only when `_state_path(session)` does not exist yet (first call of a session, so cost is once per session, not per tool call). It lists `state_dir`, considers names starting with `read-dedupe-` (this also catches the `.tmp` leftovers of `_save`, :110, and atomic_io temp files), skips `keep`, and unlinks entries whose `st_mtime` is older than `PRUNE_DAYS = 14`, at most `PRUNE_MAX = 100` per run. Every OS error is swallowed (fail open, nothing on stderr, exit 0 stays). Files not starting with `read-dedupe-` (other hooks' state in the same dir) are never touched.
Done when: Step 1 tests green; keep lines <= 100 (hooks are not in the ruff paths, but the style holds).

### Step 2 - A-F6 (read-dedupe): drop rows when the file changed on disk
Step files: .claude/hooks/read-dedupe.py. Design (no registration change): every `Read` stores a signature `[st_mtime_ns, st_size]` of the file in its path entry (`_entry`, :121-125, tolerant of old entries without it). Before a Read is counted in `observe` (:139-159), the caller passes the current signature; if the entry has a signature and it differs, the entry's `rows`, `reads` and `q` are reset first (the file changed since the last read, whoever changed it: a Bash `sed -i`, `git checkout`, a formatter, another tool), then the new read is recorded as the first. A missing/unreadable file or a stat error stores no signature and never clears (fail open: at worst a hint the old code also gave). `_classify` (:182-196) returns the stat signature as a 4th element for reads (`("read", key, rng, sig)`; the write branch stays a 3-tuple and `_record` calls `observe(state, *call)`, so `observe(state, kind, key, rng, sig=None)` takes the new argument as an optional last parameter and existing direct callers and mutant tests keep working). `os.stat` of the path, relative paths resolved against `payload.get("cwd")` or `os.getcwd()`; any failure -> `None`. Old state files (no `sig`) load unchanged; the first read after the upgrade only records the signature.
Why not parse Bash commands here: the matcher at settings.json:211 never sends Bash to this hook, so command parsing would be dead code, and a command parser cannot see `git checkout` or a script's writes; the stat check sees all of them. One extra `os.stat` per Read, inside the existing 5 s budget.
Done when: Step 1-2 tests green; the docstring lines 4-11 mention the signature rule.

### Step 3 - A-F7: read-dedupe joins the profile system
Step files: .claude/hooks/read-dedupe.py, src/claudekit/profiles.py, .claude/profiles/minimal/profile.json.
- read-dedupe.py `main` (:224-226): after the `CK_NO_READ_DEDUPE` check add `if os.environ.get("ECC_HOOK_PROFILE") == "minimal": return 0` (the exact-spelling form loop-detect.py:122 and dod-stop-gate.py:156 use, which `_scan_python` models, profiles.py:430-472). Update the docstring Advisory paragraph (:16).
- profiles.py:58-77: add `"read-dedupe": "read-dedupe.py",` right after the `"loop-detect"` entry (:72; the dict is not strictly sorted).
- minimal/profile.json hooks block: add `"read-dedupe": "off",` after `"loop-detect"` (:20).
Effect: `ck profile show/explain` now lists the hook, `ck doctor` `check_declarations` verifies it, and `ECC_HOOK_PROFILE=minimal` silences the hint. `standard`/`strict` unchanged (the base layer gives every guarded hook `on`, profiles.py:153).
Done when: `tests/test_profiles.py` stays green (it derives everything from `GUARDED_HOOKS`, :88, :98, :120-122); Step 3 tests green; `ck doctor --strict` in the worktree reports no new problem; `python3 scripts/gen-docs.py --check` stays green (a grep of `scripts/*.py` finds no `GUARDED_HOOKS` reference and read-dedupe is already a counted hook, so no count moves; if it nevertheless reports drift, stop and report it to the reviewer instead of hand-editing counts).

### Step 4 - A-F28: stop_hook_active deny-list
Step files: .claude/hooks/dod-stop-gate.py, tests/test_dod_stop_gate_mutants.py.
dod-stop-gate.py: add `_stop_active(payload)` next to `_failed` (:67): for each of `stop_hook_active`, `stopHookActive` take the value; that key is inactive when `not value` (None, `False`, `0`, `0.0`, `""`) or when it is a string whose `strip().lower()` is in `("false", "0", "no", "off")`; the gate treats the stop as a retry (allow) when either key is active. Anything else (`True`, `1`, `"true"`, `"yes"`, any other truthy value) stays active, so a harness that sends `"true"` or `1` keeps the fail-open allow and the gate can never start blocking a retry. Replace :154 with `if _stop_active(payload):   # M1`. Update the module docstring (:10, :13) and README.md:166-185 wording ("a false value, including the string "false", does not count").
tests/test_dod_stop_gate_mutants.py:39: the M1 anchor becomes `'if _stop_active(payload):'` (the mutant replaces it with `if False:`; the scenario at :24 still sends `True`, baseline 0, mutant 2). The new false-form cases live in `tests/test_dod_stop_gate_ce2.py`.
Done when: Step 4 tests green and the mutant file green.

### Step 5 - A-F6 (dod-stop-gate): Bash writes to code files count as edits
Step files: .claude/hooks/dod_cmd.py, .claude/hooks/dod-stop-gate.py.
dod_cmd.py: new pure function `shell_written_paths(command)` returning the list of paths a Bash command writes (existing helpers: `blank_quotes`, `_segments`, :23-34; `import shlex` added).
- Heredocs first: `_strip_heredocs(command)` walks the lines; a line matching `<<-?\s*(['"]?)(\w+)\1` (not `<<<`) is kept, and every following line up to the one whose `strip()` equals the delimiter is dropped as data. So `cat > x.py <<'EOF'` plus a body containing apostrophes yields `x.py` and the body is never tokenised.
- Tokenise with `lex = shlex.shlex(text.replace("\n", " ; "), posix=True, punctuation_chars=True)`, `lex.whitespace_split = True`, `lex.commenters = ""` (the default `#` commenter would drop the rest of the command; a `#` stays an ordinary word char). `;`, `&&`, `|`, `>`, `>>`, `>&` become their own tokens; `2>&1` becomes `2`, `>&`, `1`, so it is never a write. A `ValueError` on the whole text falls back to tokenising each physical line alone, a `ValueError` on a line yields nothing for that line (fail open).
- Walk the tokens segment by segment (split on `;`, `&&`, `||`, `|`, `&`). Recognised write forms, each yielding named paths only:
  1. redirect: a `>` or `>>` token followed by a path token (not `/dev/null`, not starting with `&`);
  2. `tee [-a] PATH...` (non-option operands);
  3. `sed` with `-i`/`-i.bak`/`--in-place` and `perl -i`/`-pi`: operands that look like paths (contain a `.` extension or `/`) after the script argument;
  4. `cp`, `mv`, `install`, `ln`, `rsync`: the last operand;
  5. `python[3] -c`/`node -e`/`ruby -e`/`perl -e` bodies matched with `open\(\s*['"]([^'"]+)['"]\s*,\s*['"][wa]` and `Path\(['"]([^'"]+)['"]\)\.write_(?:text|bytes)\(`.
Everything else (dynamic paths, variables, `$(...)`, `git`/`patch`, scripts run by name) yields nothing. Quoted text is data: `echo "x > a.py"` is one token, so it yields nothing. Known false positive, accepted (costs one extra Stop prompt): `echo ok # > a.py`.
dod-stop-gate.py `_scan` (:113-143): the `if path: ... else: receipt` branch becomes
```
path = _edit_path(name, tool_input)
if path: edits.append((seq, path, ident))
else:
    wp = _bash_edit_path(name, tool_input)      # None unless a Bash write to a code path
    receipt = _receipt_kind(name, tool_input, test_cmds)
    if wp: edits.append((seq, wp, None if receipt else ident))
    if receipt: receipts.append((seq + 0.5 if wp else seq, ident, receipt))
```
`_bash_edit_path` returns the last of `[p for p in dod_cmd.shell_written_paths(cmd) if code path]` or None, where "code path" reuses the `_edit_path` predicate on the path (`CODE_EXT` suffix, and `IGNORED_PARTS` tested against `"/" + path` so relative `.claude/plans/x.py` and `changelog.d/..` are ignored too; `IGNORED_PARTS` is at :37). Same-command rule: a Bash call that is both a code-file write and a test/lint receipt (`sed -i x.py && pytest`) records the edit at `seq` and the receipt at `seq + 0.5`, so the receipt counts as AFTER the edit (the gate at :172 needs strictly later), and its edit entry uses `ident=None` so a failed run is not filtered away by :168 (the edit really happened; the failed receipt then blocks through `latest_failed`/`test_failed`). Left-to-right command order is assumed; `pytest && sed -i x.py` is mis-credited as verified, which is the fail-open direction and is pinned by a test as a known limit. A Bash call that only writes (no receipt) is a normal edit and is dropped when its own result failed (:168), like a failed Edit.
Docstring (:4-10) and README.md:166-175 get one sentence: Bash writes to named code files count as edits.
Done when: Step 5 tests green; every existing `tests/test_dod_stop_gate*.py` green (notably `test_dod_stop_gate_runner.py:17` `pytest -q 2>&1 | tee out.txt`: `out.txt` is not a code path, so it stays a plain receipt).

### Step 6 - A-F19: re-advise a persisting loop, bounded
Step files: .claude/hooks/loop-detect.py. State gains two optional fields next to the existing `calls` and `advised` (both kept, same bounds, so `tests/test_loop_detect.py:50-60` and old readers keep working): `n` (total calls recorded in this session, int) and `adv` (`{key: [n_at_last_advice, times_advised]}`, at most `MAX_ADVISED` = 50 keys, oldest by `n_at_last_advice` dropped). New constants `MAX_ADVICES = 3` (total advices per key: the first plus 2 repeats) and `REPEAT_GAP = 6`. `_state_from_text` (:37-46) loads them tolerantly (missing or wrong type -> `0` / `{}`; an `adv` value that is not a list of two ints is dropped). `_step` (:80-86): `n += 1`; the window count `calls.count(key) >= THRESHOLD` is still required (the loop must be live; the cumulative `n` is used only for spacing, because `calls.count` saturates at 20). Migration happens at step time for the current key only: when `key` is in the old `advised` list but has no `adv` entry, set `adv[key] = [n, 1]` and do not advise on this call, so an old state file never causes an instant re-advice. Otherwise advise when the key has no `adv` entry (first advice; also append to `advised` as today), or `times < MAX_ADVICES` and `n - n_at_last >= REPEAT_GAP`; then store `[n, times + 1]`. First advice text is unchanged (`ADVICE`, :23, which tests match). Repeat text: `"loop-detect: same call repeated %d times in the last %d calls (reminder %d of 2): stop repeating it and change approach."` with the window count, `WINDOW` and the repeat number. A broken loop (window count back under 3) is never advised. Docstring (:1-9) and `.ai/HOOKS.md:64` updated ("advises on the 3rd identical call, then again every 6 calls while it persists, at most 3 times per key").
Existing tests unchanged and still true: `test_advice_once_per_key` (6 calls -> 1 advice, because the 2nd advice needs the 9th call), `test_parallel_identical_calls_advise_exactly_once` (6 parallel calls, `tests/test_loop_detect_audit.py:54-59`).
Done when: Step 6 tests green; the two existing tests above green and unmodified.

### Step 7 - docs and changelog
- docs/HOOKS.md:145 (loop-detect row): append "then again every 6 calls while the loop persists, at most 3 times per call". docs/HOOKS.md:146 (read-dedupe row): add "`ECC_HOOK_PROFILE=minimal` silences it" and "a file changed on disk since its last Read resets that file's count". Line :148 (retry gate, E-D1) is already correct and is not touched.
- .claude/hooks/README.md: dod-stop-gate section (:166-185) as in Steps 4-5; add the read-dedupe profile sentence next to any read-dedupe mention (grep first; skip if none). Lines :181-183 (E-D3) are already correct.
- .ai/HOOKS.md:64: Step 6 sentence. .ai/HOOKS.md:66 (E-D1): replace "ships UNWIRED (owner adds the dispatch-registry row)" with "dispatched via the `dispatch-registry.json` row (tier blocking)", keep the rest of the cell.
- changelog.d/fix-ce2-hooks.md (format per `changelog.d/README.md`; use the existing `### Fixed`/`### Changed` titles of `[Unreleased]`):
  ```
  ### Fixed
  - read-dedupe: session ids that differ only in punctuation or length no longer share a state file, state files older than 14 days are pruned, a file changed on disk since its last Read resets its repeat count, and `ECC_HOOK_PROFILE=minimal` now silences it (it is declared in the `minimal` profile).
  - dod-stop-gate: `sed -i`, redirects, heredoc-fed `cat >`, `tee`, `cp`/`mv` and inline-script writes to named code files count as edits; a `stop_hook_active` of `"false"` or `"0"` no longer counts as active.
  - loop-detect: a persisting identical-call loop is advised again every 6 calls (at most 3 advices per call).
  - docs: `.ai/HOOKS.md` no longer calls the retry-receipt gate unwired.
  ```
  Check: `python3 scripts/build-changelog.py --check`.

## Tests (red-first; each docstring states the OLD behaviour)

tests/test_read_dedupe_ce2.py (new, < 200 lines, imports `run_hook`, `read`, `hint_of`, `state_rows` from `read_dedupe_helpers`):
1. `test_session_ids_differing_only_in_punctuation_do_not_share_state` (A-F12). Old: `a/b`, `a b` and `ab` all wrote `read-dedupe-ab.json`. Run one Read of one file under each id; assert 3 distinct `read-dedupe-*.json` files.
2. `test_long_ids_with_same_first_64_chars_do_not_collide` (A-F12). Old: both cut to the same 64 characters.
3. `test_plain_session_id_keeps_its_file_name` (guard): id `s1` -> `read-dedupe-s1.json` exactly.
4. `test_old_state_files_are_pruned_on_a_new_session` (A-F12). Old: nothing ever deleted. Pre-create `read-dedupe-old.json` and `read-dedupe-old.json.9.tmp` with `os.utime` 15 days back, `read-dedupe-recent.json` 1 day back, `other-hook-old.json` 15 days back; a Read in session `fresh` deletes the two old read-dedupe files, keeps the recent one, the foreign one and its own.
5. `test_prune_runs_only_on_first_call_of_a_session`: second Read in the same session does not delete a freshly aged file (pins "once per session").
6. `test_bash_edited_file_resets_the_repeat_count` (A-F6). Hint timing alone does not tell old from new (both hint on the 3rd read of a run), so the assertions are on the state and the hint text. Read the file 3 times (hint on the 3rd), rewrite it with a different size outside the hook (stands in for a Bash `sed -i`), then Read twice more: new code gives no hint on reads 4-5 and `state_rows` shows 2 rows with `reads == 2`; a 6th Read hints with "read 3 times" (old: no reset, hint says "read 6 times" and `state_rows` has 6 rows).
7. `test_unchanged_file_still_hints` (guard): same Reads without touching the file hint on the 3rd, exactly as `tests/test_read_dedupe.py` already asserts.
8. `test_state_without_signature_loads` (guard): hand-written old state JSON without `sig` is accepted; first Read records the signature, nothing raises, exit 0.
9. `test_missing_file_never_clears` (guard): Read payload for a path that does not exist records no signature and does not crash.
Red check: run 1, 2, 4, 6 against the unmodified hook and record that they fail.

tests/test_hook_profile_ce2.py (new, < 100 lines):
1. `test_read_dedupe_silent_under_minimal` (A-F7). Old: hint still emitted under `ECC_HOOK_PROFILE=minimal`. Three overlapping Reads with `env={"ECC_HOOK_PROFILE": "minimal"}`: no stdout, exit 0, and no state file written.
2. `test_read_dedupe_active_under_standard_and_strict`: same calls under `standard` and `strict`: hint on the 3rd. Also `Minimal` (non-canonical) still hints (exact-spelling rule, as `tests/test_loop_detect.py:77-81`).
3. `test_read_dedupe_is_declared_and_described`: `"read-dedupe" in profiles.GUARDED_HOOKS`; `profiles.resolve(ROOT, "minimal", env={}).value("hooks", "read-dedupe") == "off"` and `"standard"` gives `"on"`; `profiles.check_declarations(ROOT) == []`.

tests/test_dod_stop_gate_ce2.py (new, < 200 lines, imports `edit`, `bash`, `result`, `write_transcript`, `run_hook` from `_dod_stop_fixtures`; every run passes `profile="standard"`):
A-F28:
1. `test_string_false_stop_hook_active_does_not_allow` (old: exit 0 because `"false"` is truthy). Edit-only transcript, `{"stop_hook_active": "false"}` -> exit 2. Parametrize over `"false"`, `"False"`, `"0"`, `0`, `False`, `None`, `""`, `"off"`, for both key spellings.
2. `test_true_forms_still_allow` (guard, both directions): `True`, `1`, `"true"`, `"True"`, `"yes"` -> exit 0.
A-F6:
3. `test_bash_sed_i_on_code_file_without_tests_blocks` (old: exit 0, edit invisible): `bash("sed -i 's/a/b/' src/x.py")` alone -> exit 2.
4. Parametrized positives, each -> exit 2: `cat > a.py <<EOF`, `echo hi >> app.py`, `printf x | tee -a lib.go`, `cp a.py b.py`, `python3 -c "open('m.py','w').write('x')"`, `perl -pi -e 's/a/b/' z.rb`, and a heredoc with a real body containing an apostrophe: `"cat > h.py <<'EOF'\nprint(\"it's\")\nEOF"` (the body must not be tokenised).
5. Parametrized negatives, each -> exit 0 (no edit seen): `echo "x > a.py"` (quoted `>`), `pytest -q 2>&1 | tee out.txt`, `cat a.py > /dev/null`, `ls > out.log` (non-code ext), `echo x > .claude/plans/p.py` and `echo x > changelog.d/x.py` (IGNORED_PARTS), `git status`, malformed quoting `echo "unterminated > a.py` (fail open).
6. `test_bash_write_then_later_pytest_passes`: write via Bash, then `bash("pytest")` + passing result -> exit 0.
7. `test_same_command_write_and_pytest_counts_receipt`: `sed -i 's/a/b/' x.py && pytest -q` + passing result -> exit 0.
8. `test_same_command_failed_run_still_blocks`: same command, result `is_error=True` -> exit 2 (the `ident=None` rule; without it the failed Bash would be filtered out as a failed edit and the gate would allow).
9. `test_test_then_write_is_known_limit`: `pytest -q && sed -i 's/a/b/' x.py`, passing -> exit 0, with a docstring naming it a fail-open limit.
10. `test_failed_pure_bash_write_is_not_an_edit`: `cp a.py b.py` with `Exit code 1` result, nothing else -> exit 0.
Mutants (recorded by the implementer in the PR body): (a) make `shell_written_paths` return `[]` -> 3, 4 fail; (b) drop the `ident=None` rule -> 8 fails; (c) drop the `seq + 0.5` -> 7 fails; (d) revert `_stop_active` to truthiness -> 1 fails; (e) drop `_strip_heredocs` -> the heredoc case in 4 fails.

tests/test_loop_detect_ce2.py (new, < 130 lines, defines its own 10-line `_call`/`_advice` at the top, mirroring `tests/test_loop_detect.py:15-29`, rather than importing private helpers from another test module):
1. `test_persisting_loop_is_advised_again` (A-F19). Old: 1 advice in 9 identical calls. Now: advice on call 3 and call 9, none on 4-8; second text contains `reminder 1 of 2`.
2. `test_advice_is_capped_at_three_per_key`: 30 identical calls -> exactly 3 advices (3, 9, 15), none on 16-30 even though the window count stays at 20 (this is why the cadence uses the cumulative counter, not `calls.count`).
3. `test_broken_loop_is_not_re_advised`: 3 identical (advised), then 20 different calls (the key leaves the 20-call window), then the same key twice more (window count 2) -> no second advice even though `n - n_at_last >= 6`.
4. `test_old_state_file_does_not_trigger_instant_re_advice` (compat): hand-write a state with `calls` = 3 copies, `advised` = [key], no `n`/`adv`; the next identical call gives no advice and writes an `adv` entry for the key.
5. `test_first_advice_text_unchanged`: call 3 contains `same call repeated 3 times: change approach`.
6. `test_adv_state_is_bounded`: 60 distinct keys each repeated 3 times -> `len(state["adv"]) <= 50` and `len(state["advised"]) <= 50`.

## Testing strategy
Behavioural: every test runs the real hook as a subprocess (or `load_hook` for dod) in a tmp project and asserts exit code, stdout/stderr and state files on disk. Targeted run on the Pro: `ck-bg python3 -m pytest tests/test_read_dedupe*.py tests/test_hook_profile_ce2.py tests/test_dod_stop_gate*.py tests/test_loop_detect*.py tests/test_profiles*.py tests/test_hook_inventory.py tests/test_stale_docs.py tests/test_install_gitignore_state.py -q`. Then the full suite once in the main session. Run the new read-dedupe tests once with `ECC_HOOK_PROFILE=minimal` exported to prove the helper isolation (Step 0).

## Validation commands
`ruff check src/ tests/ scripts/ .claude/operations/scripts/`; `mypy`; `python3 scripts/gen-docs.py --check`; `python3 scripts/gen-registry.py --check` (must stay green: no registry edit is made); `python3 scripts/build-changelog.py --check`; `python3 scripts/gen-plan-index.py --check`; `ck doctor --strict`; `python3 -m py_compile .claude/hooks/read-dedupe.py .claude/hooks/dod-stop-gate.py .claude/hooks/dod_cmd.py .claude/hooks/loop-detect.py`.

## Rollback plan
One PR on fix/ce2-hooks; `git revert` restores every old behaviour. State files written by the new hooks carry extra optional fields (`sig` in read-dedupe entries, `n`/`adv` in loop-detect state) and a hashed file name for non-plain session ids; old hooks ignore the extra fields and simply use a different file name for such ids. Removing `read-dedupe` from `GUARDED_HOOKS` must be done together with the hook guard and the profile row (`profiles.py:197-200` raises on a profile row whose id is not guarded).

## Risk assessment
- Highest: Step 5 shell parsing. Mitigation: only named paths with a code extension count, heredoc bodies are data, any tokenizer error returns nothing, a negative test table, and the gate still blocks at most once and fails open on every internal error. A false positive costs one extra Stop prompt; a false negative is today's behaviour.
- Step 3 touches `profiles.py` (a `ck doctor` and `ck profile` source; imported by the CLI). Mitigation: `tests/test_profiles.py` derives from `GUARDED_HOOKS`, so it checks the new row against the hook's real guard; run `ck profile show minimal` once. Project-graph blast radius was not queried; the file is a single dict entry.
- `gen-docs --check` is not expected to move (Step 3 Done-when); a surprise is reported, not hand-fixed.
- Existing test `tests/test_dod_stop_gate_mutants.py:39` anchors on the exact old line; Step 4 updates it in the same change.
- `.ai/SESSION_STATE.md` and `.ai/CHANGELOG_AI.md` are deliberately not in Files: four parallel batches would conflict there; the merge coordinator updates them once.
- `tests/test_read_dedupe_audit.py:64-66` reads the state JSON and `tests/test_read_dedupe_mutants.py:67` anchors on the `session = _safe(...)` line; both are untouched by the added optional `sig` field and the unchanged `main` line. The implementer still runs the read-dedupe test group after Step 2 before continuing.
- Prior hits: none relevant (see Agreed rules checked); this plan differs from nothing previously rejected because nothing matched.

## Code quality
No module-level mutable state (new constants only). Tests split by job and kept under 200 lines each; shared setup stays in `read_dedupe_helpers.py` and `_dod_stop_fixtures.py`; one parametrised table per positive/negative command set instead of copies. Shell tokenising lives once in `dod_cmd.py` (pure functions, unit-testable), next to the existing command helpers.
