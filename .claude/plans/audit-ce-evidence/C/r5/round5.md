
# ROUND 5 (final survivor table, corrected lines, F4/F7 verdict, N9)
Isolation: `claudekit.__file__` = <root>/r3/fresh/src/claudekit/__init__.py in every mutation row; rootdir `fresh` under <root>/r3; PYTHONDONTWRITEBYTECODE=1, `-p no:cacheprovider`, /usr/local/bin/python3. `git -C r3/fresh status --short` = 0 lines before the batch, after every mutant (column tree_dirty_after=0) and after the batch (clean_after=0). Machine load was 400-600 on the Pro, so the first attempt (serial, 550 s alarm, r5/results-attempt1-M2-timeout.txt) timed out on M2 with no summary line and was discarded; the final run used `-n 6 --dist loadfile`, alarm 1700 s. Scripts: r5/run5.sh, r5/mut5.sh; per-mutant full logs r5/logs/*.log; summary r5/results.txt. Test sets were built by grep over tests/*.py for the mutated module/script names (file counts in the table).

## 1. Final survivor table (same sed mutations as r3/runmuts.sh and runmuts2.sh)
| id | tests run (files / count) | result | verdict |
| M2 secret mode 0600 -> 0644 | 15 files (atomic_io, task-checkpoint, fleet-sync refs) / 480 | 1 failed: test_io_doctor_residuals.py::test_secret_new_file_is_0600_even_at_umask_zero | KILLED (round 4 missed that file) |
| M16 task-checkpoint.py:58 symlink guard `if False` | 28 files (task-checkpoint refs, tasks/, reflection_ledger, session-start) / 964 passed 1 xfailed | none died | REAL GAP (N12 stands) |
| M22 failure-classify.py:31 MAX_BYTES x10 | 2 files (grep finds only test_failure_classify, test_failure_classify_wiring) / 72 passed | none died | REAL GAP (the 200 KiB read cap is untested) |
| H1 handoff_receipt.py:137 `version > SCHEMA_VERSION` +1 | 9 files (all `handoff|save-session|resume-session` refs) / 175 passed | none died | REAL GAP (only test_handoff_receipt imports the module) |
| H2 handoff_receipt.py:114 `len(items) > _MAX_ITEMS` +1 | same / 175 | none died | REAL GAP |
| H3 handoff_receipt.py:58 `pending[:_MAX_ITEMS]` +1 | same / 175 | none died | REAL GAP |
| H4 handoff_receipt.py:52 rename `split(" -> ")[-1]` -> `[0]` | same / 175 | none died | REAL GAP (rename lines untested) |
| FS1 fleet_sync_carry.py:65 `if count != 1` -> `if False` | 7 files (fleet-sync refs, 008_batch2_merges, skills_profile_preserved, atomic_io_review_fixes ...) / 342 passed | none died | REAL GAP (ambiguous-anchor refusal untested) |
| FS2 "gap-lens already present" -> always add | same 7 files / 342 | 1 failed: test_atomic_io_review_fixes.py::test_routing_edit_lf_unchanged_shape | KILLED |
| FS4 CRLF branch `if False` | same / 342 | 1 failed: test_atomic_io_review_fixes.py::test_routing_edit_keeps_crlf | KILLED |
| SS1 session-start.sh:396 `head -n 3` -> 30 | 21 files (`session.start|session_start`) / 710 passed | none died | EQUIVALENT in practice: `task-checkpoint list --max 3` (cmd_list -> pick_unfinished limit) already prints at most 3 one-line entries (whitespace collapsed at task-checkpoint.py:132); `head` is defence in depth, killable only with a stubbed multi-line `list`. Not a finding. |
| SS2 session-start.sh:398 scanner gate -> `cat >/dev/null` | same 21 files / 710 passed | none died | REAL GAP (N11 stands) |
Not re-run (not on the list): M5 (O_NOFOLLOW on temp file) stays "equivalent, 23 passed" from batch 1.
Totals after round 5: 36 mutants; 26 killed (23 + M2, FS2, FS4); 10 survived = 8 real gaps (M16, M22, H1, H2, H3, H4, FS1, SS2) + 2 equivalent (M5, SS1). Lesson: round 4's partial test sets inflated the gap count by 3; the 3 killed rows died in files that reach the module only through a helper or a side import (test_io_doctor_residuals, test_atomic_io_review_fixes).

## 2. Corrected line numbers (grep -n on r3/p = commit 510331b2; file .claude/operations/scripts/review-risk.py)
N1: read_range = lines 56-66; `git diff --name-status` call line 60; `parts[-1]` line 63 (old path dropped for renames).
N2: same function: name-status call line 60 and the `-U0` diff at 64-65 (git quotes non-ASCII paths; fix `-z` / `core.quotepath=off`).
N3: read_plan = lines 69-83; `Files:` test at line 76 (bare `Files:` -> inner loop adds nothing -> `return files, None` at line 82 with an empty list); the "no Files: line" error is line 83.
N4 (wording corrected; executed once, r5/probe-n4.sh): the state ENTRY is a dict, its `budget` VALUE is the non-dict. State `{"R":{"budget":5,"lenses_used":7}}`: `lens` -> `AttributeError: 'int' object has no attribute 'get'` at line 208 (`entry.get("budget", {}).get("max")`), rc 1; classify is fine (rc 0). `lenses_used` not a list -> `TypeError: 'int' object is not iterable` at line 209, `lens` rc 1. Entry itself a string `"x"` -> AttributeError in `lens` (lines 207-208) and in classify (line 160 `state.get(key, {}).get("lenses_used", [])`), rc 1. The header promises exit 0/2 only.
N5: state_path = lines 133-134; the cwd fallback is line 134 (`os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()`).
N6: KEYWORDS regex line 32; applied to added lines at line 97.
Extra: F4's crash site is task-checkpoint.py:118 (`last_activity`), sort call at 128; the session-start task block is session-start.sh:394-403 (F7 said ~388-402; `list --max 3 | head -n 3` is line 396, scanner gate 397-398, print 401). M16 guard = task-checkpoint.py:58. N8/N9 carry sites: fleet_sync_carry.py:45 (`CHECKLIST_LINE[s]`), 49 (carry_routing_lines), 65 (`count != 1`), 83 (carry_autocompact_window).

## 3. F4 vs F7 reconciliation (r5/probe-f47.sh; full install r4/f7-proj; session-start run for real)
Two different file shapes had been mixed up. Same project, one valid open task `good` plus one bad file:
- baseline (only `good`): `list` prints it; session-start shows the "Unfinished tasks" header and the `good` line.
- F4 shape `{"schema":1,"slug":"p2","status":"open","created":"x","steps":[]}`: `list` -> `ValueError: invalid literal for int() ... 'x'` (last_activity, task-checkpoint.py:118) rc 1; session-start rc 0, header count 0, `good` count 0, 0 stderr lines, nothing in hooks.log. ONE bad file hides EVERY unfinished task, silently.
- F7 shape `{"slug":"bad","status":"open","created":"x"}` (the round-4 replay; no `schema`, no `steps`): parse() rejects it as corrupt and skips it; `list` rc 0 prints `good`; session-start still shows `good`. Nothing is hidden. The round-4 F7 "silent hide" replay was a non-repro because its file never reached last_activity and no valid task sat beside it.
VERDICT: F4 is CONFIRMED and is the real silent-failure bug (raise low -> medium: one typed-wrong file silently drops the whole resume list at session start, no log line). F7 as written ("one hostile note hides ALL task lines") is a separate claim about the injection scanner that this probe did not exercise; keep it only as the weak enhancement "no log line when the scanner gate drops the block", and fold the diagnostic into F4's fix: validate types in parse() (created/ts int), skip and WARN on bad files in `list`, log when the block is dropped.

## 4. N9 `{"r":"python"}` (executed once, r5/probe-n9.py, HOME=<root>/r5/home-n9, module under <root>/r3/p)
`~/.claude/fleet-private.json` = `{"r":"python"}` loads without error (`STACKS['r'] = 'python'`, a str), then `carry_routing_lines(cr, 'python', dry)` -> `KeyError 'p'` for BOTH dry=True and dry=False (the string is iterated per character; fleet_sync_carry.py:45 `CHECKLIST_LINE[s]`). N9 CONFIRMED by execution; fleet_sync_config.py:30 has no type check on the loaded JSON.
