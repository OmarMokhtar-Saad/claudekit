# Audit A: Stop/PostToolUse hooks and profiles (commit 510331b2)

STATUS: COMPLETE (round 2). All of F1-F14 re-reproduced from a fresh archive (<root>/fresh, <root>/freshproj); #169, #164/#166, #111/#113/#118, #152 and the mutation rows done: see 'CONTINUATION (round 2)' at the end (F15-F28, 31 mutants: 20 RED / 11 GREEN gaps). Old text below is round 1.
NOT done: hand-applied mutants beyond the canary, memory-budget behaviour matrix, dispatch latency numbers
(background run b3343z887 output at /private/tmp/claude-501/-Users-omarmokhtar-IdeaProjects/5bf45b12-b17a-4876-b34a-8f736b153f69/tasks/b3343z887.output),
fresh-archive re-run of each repro (repros ran against `proj-full`, installed from the archive copy via install.sh --full;
a clean re-run from a second archive was NOT done, so every finding below is "verified once on the archive-derived install").

## Isolation proof (coordinator trap)
Plain `python3` imports the REAL checkout:
    cd <root>/src; python3 -c "import claudekit;print(claudekit.__file__)"
    -> /Users/omarmokhtar/IdeaProjects/claudekit/src/claudekit/__init__.py   (NOT the copy)
With `PYTHONPATH=<root>/src/src` (now in tools/run.sh):
    IMPORT: /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/A/src/src/claudekit/__init__.py
tests/conftest.py:34 also inserts <root>/src/src first, so the earlier pytest runs used the copy; canary re-run below was repeated WITH PYTHONPATH and result is identical.
Hook probes ran the installed copies in `<root>/proj-full/.claude/hooks/` (hooks do not import claudekit except command-guard.sh/lib.sh/pre-commit/pre-push/output_filter via shell calls, not exercised here).
Python used: /usr/local/bin/python3 (3.12.8, pytest 9.0.2); PATH python3 is 3.14 without pytest. Install: HOME=<root>/home.

## Coverage table
| PR | Topic | Status |
|---|---|---|
| #154 | dod-stop-gate | tested: steps 1,2,5 (wiring, 45-case matrix, big-transcript/deadline cases) |
| #162 | dod-stop-gate require-pass | tested: step 2 (failed-test-then-lint cases) |
| #167 | dod-stop-gate wired into settings | tested: step 1 (Stop entry present, runs under minimal/standard/strict) |
| #168 | GUARDED_HOOKS dod + exact-case guard | tested: step 2 (Minimal/MINIMAL/strict/empty/python), canary |
| #169 | brief-contract-gate / loop-detect guards | NOT tested (context) |
| #153 | read-dedupe | tested: steps 1,2 (17-case matrix) |
| #164, #166 | advisory timeouts / read-dedupe wiring | tested: step 1 (all PostToolUse timeouts listed; every Stop+PostToolUse command executed under 3 profiles, rc 0 except dod block) ; step 4 (what a timeout does) NOT tested |
| #111, #113, #118 | memory-budget | NOT tested beyond wiring (SessionStart+Stop entries present, rc 0); code read only |
| #106, #114 | hook wiring / fail-closed inventory | partial: settings inventory read; tests/test_fail_closed_events.py, test_hook_stdin_wiring.py run green in baseline |
| #152 | dispatch latency gate | partial: probe/test read, CI wiring checked (serial job in ci.yml/release.yml); measured latency run unfinished |

## Baseline (unmutated, copy at base commit)
tests/test_dod_stop_gate.py test_dod_stop_gate_mutants.py test_read_dedupe.py test_read_dedupe_mutants.py test_memory_budget_hook.py test_memory_budget_followups.py test_profiles.py test_profiles_python_guards.py test_hook_latency.py test_fail_closed_events.py test_hook_stdin_wiring.py
-> `276 passed in 105.83s`  (rootdir: <root>/src)

## Mutation target table
| id | guard file:line | mutation | test files | result |
|---|---|---|---|---|
| CANARY | src/claudekit/profiles.py:67 | delete row `"dod-stop-gate": "dod-stop-gate.py",` (tools/mut.py) | tests/test_profiles.py tests/test_profiles_python_guards.py | RED: `28 failed, 40 passed` (rootdir <root>/src, IMPORT line under <root>); restored, `git status` clean, then `69 passed` |
| D1 | dod-stop-gate.py:33 | IGNORED_PARTS -> () | test_dod_stop_gate*.py | not run |
| D2 | :29 | AGENT_TOOLS drop "Task" | same | not run |
| D3 | :30 | VERIFIER_AGENTS drop "code-reviewer" | same | not run |
| D4 | :112 | lint branch `return None` | same | not run |
| D5 | :54-57 | drop `lines[1:]` fragment guard | same | not run |
| D6 | :126 | drop deadline check | same | not run |
| D7 | :70 | drop notebook_path | same | not run |
| RD1 | read-dedupe.py:123 | EVERY modulo change | test_read_dedupe*.py | not run |
| RD2 | read-dedupe.py:112 | remove WRITE-CLEARS pop | same | not run |
| MB1 | memory-budget.py:41 | `>` -> `>=` on INDEX_CUT_LINES | test_memory_budget*.py | not run |
| GH | profiles.py GUARDED_HOOKS | remove `loop-detect` / `brief-contract-gate` row | test_profiles*.py | not run |
dod-stop-gate M1-M11 are already pinned by tests/test_dod_stop_gate_mutants.py (reviewed, not re-applied). No mutation gap is claimed; none was measured.
Replay helper: `python3 <root>/tools/mut.py <file> '<old>' '<new>'` then `git -C <root>/src checkout -- <file>`.

## Findings (all verified once against the archive-derived install; see tools/*.py)
Repro prefix for every dod item: `cd <root>; python3 tools/dod_probe.py <root>/proj-full/.claude/hooks/dod-stop-gate.py` (builds transcripts; HOOK exits 2 = block).

[F1] bug, medium. dod-stop-gate.py:35-41 TEST_RUN accepts any command that merely contains the word as a token. Edit a .py, then Bash `pip install pytest`, `grep -n pytest README.md`, `echo pytest`, `git commit -m 'ran pytest'` (all result ok) -> rc=0 (allowed) although no test ran. Observed: `pip install pytest rc=0`, `grep pytest README rc=0`, `git commit -m 'ran pytest' rc=0`. Fix: require the matched word at command-position of a segment, ignore quoted strings, exclude `pip|npm install|grep|echo|git commit`. Note parity test pins the regex equal to delegation-report.py, so change both.

[F2] bug, low. dod-stop-gate.py:68-76,125 a FAILED or DENIED edit counts as an edit. Transcript: tool_use Edit a.py + tool_result is_error=true ("blocked by plan-gate" / "String to replace not found") -> rc=2 "code files were edited". `failed` set is never consulted for edits. Fix: drop an edit whose tool_result id is in `failed`.

[F3] gap, medium. TEST_RUN misses common runners, so a passing run is not credited and Stop blocks once: `make test`, `dotnet test` (.cs is in CODE_EXT), `bundle exec rspec` (.rb), `npm t` all -> rc=2 after a passing run. Also ignores hooks/config.json `test_cmd` and the python profile `stack.test_cmd`. Fix: also accept the project's configured test_cmd/lint_cmd; add make test|check, rspec, phpunit, dotnet test, deno test, ctest.

[F4] gap, low. CODE_EXT (dod-stop-gate.py:31) is case-sensitive and omits .php .kts .vue .svelte .dart .lua .scala .ex: edits to a.php, build.gradle.kts, a.vue, a.dart, A.PY -> rc=0 (never gated). Fix: lower-case the suffix, extend list.

[F5] bug, low. dod-stop-gate.py:98 `except ValueError` in _scan only: a transcript line of deeply nested JSON (`"["*100000 + "]"*100000`) raises RecursionError, caught by decide() generic handler -> the WHOLE gate fails open (observed rc=0 with an edit present, tools/dod_big.py last case). Fix: `except (ValueError, RecursionError)` per line.

[F6] gap, low. Bash-made edits (`sed -i ... a.py`) are not edits (rc=0); same blind spot in read-dedupe (F9). Enhancement.

[F7] enhancement, low. Stop hooks and PostToolUse read-dedupe do not follow `ECC_HOOK_PROFILE` consistently: read-dedupe has no profile guard and is not in GUARDED_HOOKS; under `ECC_HOOK_PROFILE=minimal` it still emits the hint on read 3 (observed HINT). `ck profile` therefore cannot describe it. Fix: declare/guard or document as profile-independent.

[F8] bug, low. read-dedupe.py:156 `CK_NO_READ_DEDUPE=0` silences the hook (any non-empty value). 4 reads with `=0` -> no hint; documented switch is `=1`. Other kit hooks compare `== "1"`. Fix: `== "1"`.

[F9] bug, low. read-dedupe.py false hints: (a) Read,Read,Bash(sed -i),Read -> HINT "no edit between"; (b) a Read that failed (nonexistent file, tool_response "File does not exist.") counts: 3rd failed read -> hint.

[F10] bug, low. read-dedupe.py:167-169 load-modify-save without a lock: 8 parallel PostToolUse calls on one file recorded 7 reads (observed `reads recorded: 7 of 8`). Lost updates only delay hints.

[F11] bug, medium. install.sh:1117-1128 .gitignore block lacks `.claude/hooks/.state/` and `__pycache__`; read-dedupe docstring says state is "git-ignored". In a fresh install project after one hook run: `git status --short -uall` shows `?? .claude/hooks/.state/read-dedupe-sx.json` (also `.state` is written by delegate-nudge, memory-first, batch-reads-nudge, context-budget-gate). Session state can be committed. Fix: add `.claude/hooks/.state/` (and `.claude/hooks/__pycache__/`) to ENTRIES.

[F12] enhancement, low. read-dedupe state files are never pruned (16 files after 16 sessions); `_safe()` maps different session ids to one file (`a/b` and `ab` share state) and a missing session_id shares "nosession".

[F13] bug, low. .claude/settings.json: PostToolUse post-edit-diagnostics entry uses `python3 "$CLAUDE_PROJECT_DIR/..."` with no `ROOT=${CLAUDE_PROJECT_DIR:-...}` fallback every other entry has (unset var -> path `/.claude/hooks/...`, python exits 2). Read from settings only; not executed with the var unset. Move to "suspected" if it is judged unreachable.

[F14] gap, medium. #152 latency gate measures a NoSuchTool payload (tests/hook_latency_probe.py:23-26), i.e. dispatcher overhead with no handler matching; per-tool cumulative PreToolUse cost (Bash/Edit chains) is not gated, and the 1500 ms ceiling is ~5x the 290 ms measured, so a +1.2 s regression passes. Numbers for Bash/Edit were being collected by tools/disp_lat.py (unfinished).

## Known (still open, from the plan list)
- No per-handler timeout in dispatch.sh (dispatch.sh header comment ~line 66 says macOS has no timeout(1)); PreToolUse entries in settings.json have no `timeout`, Stop entries have none either (only PostToolUse got timeouts in this wave). Still open.
- memory-budget INDEX_CUT_LINES 199-vs-200 UNVERIFIED: memory-budget.py:15 comment still says UNCONFIRMED. Still open.

## Suspected (no settled repro)
- Subagent (sidechain) tool calls may be counted as main-session receipts/edits and read-dedupe counts subagent reads against the parent's session id. A synthetic `isSidechain` record containing `pytest` was accepted as a receipt (rc=0), but real transcript layout was not verified, so not claimed as a bug.
- memory-budget: `CK_MEMORY_WARN_PCT=0` makes every non-missing index "warn" (read from code: `int("0")` is accepted, not run); `--probe --memory-dir` with no value exits 0 silently via the outer except (read only).
- docs/README counts: gen-docs --check passed ("hooks=56"); installer prints "60 hooks" for the installed tree (counts helpers/py modules); not investigated.

## Verified OK
- Every Stop and PostToolUse command in the installed settings.json runs (rc 0) under minimal/standard/strict; dod-stop-gate blocks under standard/strict and stands down under exact `minimal`; `Minimal`/`MINIMAL`/empty/python profiles block (as documented in #168).
- dod-stop-gate: tail window drop of an old edit allows (documented), 12 MiB single line, partial trailing JSON, invalid UTF-8, 6 MiB MultiEdit payload all handled; worst runtime 0.71 s on a 13 MiB file; failed-test-then-lint blocks (#162); `Exit code N` and list-form content detected.
- read-dedupe: malformed stdin (10 shapes) exit 0 silently; read-only state dir exit 0; corrupt state file recovers; path normalisation (`/p/./b.py`, `//`, `..`) dedupes; write clears.
- CI: the serial latency test is run by ci.yml (macOS part 1 and ubuntu jobs) and release.yml.

## Artifacts
tools/run.sh (isolated pytest runner), tools/mut.py, tools/dod_probe.py, tools/dod_big.py, tools/wire_probe.py, tools/rd_probe.py, tools/disp_lat.py; install dirs proj-full, proj-min (--minimal ships no hooks/settings).

---
# CONTINUATION (round 2)
Isolation: PYTHONPATH=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/A/fresh/src; /usr/bin/python3 (3.9.6) -> claudekit.__file__ = /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/A/fresh/src/claudekit/__init__.py (under <root>). Fresh archive 510331b2 at <root>/fresh (git init, base commit).

---
# CONTINUATION (round 2)
Isolation: PYTHONPATH=<root>/fresh/src; /usr/bin/python3 (3.9.6, pytest 8.4.2) -> claudekit.__file__ = <root>/fresh/src/claudekit/__init__.py (under <root>). Fresh archive 510331b2 at <root>/fresh (git init, base commit). Install under test: `HOME=<root>/home bash fresh/install.sh <root>/freshproj --full --yes`.

## R2 step 1: replay from fresh archive (probes: tools/dod_probe.py, dod_big.py, rd_probe.py, rd_race.py)
- dod_probe output on the fresh install is byte-identical to the old proj-full output (dod_fresh.txt vs dod_old.txt: SAME).
- F1 REPRODUCED (pip install pytest / grep pytest README / echo pytest / git commit -m 'ran pytest' all rc=0).
- F2 REPRODUCED (edit is_error + string-not-found rc=2). F3 REPRODUCED (make test, dotnet test, bundle exec rspec, npm t rc=2 after a passing run). F4 REPRODUCED (php, build.gradle.kts, vue, dart, A.PY rc=0).
- F5 REPRODUCED (dod_big.py "deeply nested json line" rc=0 with an edit present). F6 reproduced (`sed -i a.py` rc=0).
- F7 REPRODUCED (rd_probe #14: minimal profile still HINT). F8 REPRODUCED (CK_NO_READ_DEDUPE=0 -> no hints). F9a/b REPRODUCED (#6 HINT after sed -i; #8 [False,False,True]: failed reads counted).
- F10 REPRODUCED more strongly with tools/rd_race.py (12 parallel reads, 5 trials -> reads recorded 12,11,11,9,11). A first rd_probe run showed 8 of 8, so it is a race, not deterministic.
- F11 REPRODUCED: fresh project, base commit, one read-dedupe call with CLAUDE_PROJECT_DIR=<proj> -> `git status --short -uall` = `?? .claude/hooks/.state/read-dedupe-sx.json`; .gitignore has no .state entry.
- F12 REPRODUCED (16 files after 16 sessions; session `../../evil` -> `read-dedupe-....evil.json`).
- F13 now EXECUTED: `env -u CLAUDE_PROJECT_DIR bash -c 'python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/post-edit-diagnostics.py"'` -> "can't open file '/.claude/hooks/post-edit-diagnostics.py'" rc=2. Only reachable if Claude Code omits the var (it normally sets it); stays low.
- F14 replay is in step 2 (#152).
- NEW from the replay: (N1) `stop_hook_active: "false"` (string) is treated as active -> rc=0 (fail open); Claude Code sends a bool, so enhancement/low. (N2) Windows-style plan path `C:\p\.claude\plans\x.py` is not ignored (rc=2), cosmetic. (N3) `pytest | tail -3` with output "3 failed" and no is_error counts as a pass receipt (pipe masks exit code): same family as F1.

## R2 step 2a: #169 brief-contract-gate and loop-detect (tools/bl_probe.py, tools/disp_brief.sh; output bl_out.txt)
Wiring: loop-detect = PostToolUse matcher "" timeout 5 (settings.json); brief-contract-gate is not a direct settings row, it is a dispatch-registry.json handler (tier blocking, matcher Agent|Task) behind `dispatch.sh PreToolUse`.
Through dispatch (subagent_type=code-reviewer, so context-budget-gate does not fire first): strict + brief "hi" -> rc=2 "brief is missing ## Objective; ...", strict + full brief -> rc=0, standard + "hi" -> rc=0. Wiring OK.
Direct matrix (strict unless stated): empty stdin/garbage -> rc=2 fail closed; non-string prompt -> rc=2; `name` instead of `tool_name` honoured; exempt critics pass; Bash not gated; CRLF headings pass; bold/lowercase/trailing-text headings rejected; 5 MB prompt handled; profile unset -> rc=0 (stands down, as documented).
loop-detect: 3rd identical call -> one advisory; A/B alternation advises each key once; key order irrelevant; window of 20 respected; minimal silent; malformed stdin/ state (corrupt, wrong type) recovers; unicode ok; 8 MB input 0.75 s; read-only runtime dir rc=0.

[F15] bug, low. brief-contract-gate.py:26,45 CAP_RE has no word boundary on `scratchpad` and matches anywhere in the prompt. Repro (fresh install, strict): brief with all four headings and the line "see my scratchpadding" instead of "at most 300 words" -> rc=0 (allowed). Also `at most 300 words` placed inside the Objective body (no Report line) satisfies it. Fix: `\bscratchpad\b`, and require the size line inside the `## Report` section.
[F16] bug, low. brief-contract-gate.py:43-44 headings are matched anywhere, including inside a fenced code block: prompt = "```\n<full brief>\n```" -> rc=0. Enhancement: strip fenced blocks before matching.
[F17] bug, low. loop-detect.py state: `.claude/runtime/loop-detect-<sid>.json` is not in the installed .gitignore (same defect class as F11). Repro: after hook runs, `git status --short -uall` shows `?? .claude/runtime/loop-detect-__x__.json`. Fix: add `.claude/runtime/` to ENTRIES in install.sh:1117-1128.
[F18] bug, low. loop-detect.py:63-70 read-modify-write with no lock. 12 parallel identical calls: `calls recorded 9 of 12` and `advisories emitted 2` (one per key was intended). Repro: tools/bl_probe.py last line. Only delays/duplicates an advisory.
[F19] enhancement, low. loop-detect advises each key once per session (<=50 keys, then evicted): after the advice the 4th..7th identical calls are silent (`['-','-','ADV','-','-','-','-']`), so an agent that ignores it is never told again. Add a second advisory at 3x THRESHOLD, or document.
Known/documented (not a finding): `Strict` / ` strict ` no longer enable brief-contract-gate and `Minimal` gets loop-detect advice (changelog ce-guard-brief-loop.md, spelling delta); confirmed by the matrix (`Strict capital rc=0`, `Minimal -> ADV on 3rd call`).

## R2 step 2b: #164/#166 what a timeout does (tools/post_time.py, brn_scale.py, cpu_scale.py)
Claude Code itself enforces `timeout` in settings.json and cannot be executed here; what a kill leaves behind and which hooks can exceed their budget was measured. Stop entries and PreToolUse (dispatch.sh) entries still have NO timeout (known; dispatch.sh header lines ~66-76 state it). Machine load average was 400-470 during runs, so wall times are suspected only; CPU time (rusage) is quoted where it matters.
- State files written non-atomically by read-dedupe/loop-detect: a kill mid-write leaves truncated JSON; both reload recover (corrupt-state cases pass: read-dedupe, loop-detect). memory-budget uses os.replace (atomic).
- Each PostToolUse hook was run with an 8 MB Write/Bash payload (post_time.txt). Over their settings timeout by wall time: batch-reads-nudge (Bash 8 MB: no return within 60 s), post-tool-use.sh (Bash/Write 8 MB: 8.4 s vs 5 s); all others finish under their timeout on that load.
[F20] bug, low (CPU-time confirmed). batch-reads-nudge.py:66,91 `shlex.split` over the whole Bash command is superlinear: `echo y*N` CPU time N=25k 0.09 s, 50k 0.19 s, 100k 0.87 s, 200k 2.33 s (baseline `echo hi` 0.04 s); at 400k wall >38 s, no-space 400k >40 s (loaded machine, wall only). The #164 5 s timeout therefore turns a >~300 KB Bash command (large heredoc) into a killed hook every call. Fix: `if len(command) > 20000: return False` before shlex. Repro: `python3 tools/cpu_scale.py <proj>`.
[F21] suspected, low. post-tool-use.sh took 8.4 s on an 8 MB payload against a 5 s timeout (wall, loaded machine); not settled, CPU time not taken. Listed under suspected.

## R2 step 2c: #111/#113/#118 memory-budget behaviour (tools/mb_probe.py; output mb_out.txt)
All rows rc=0 (fail-open) as designed. Boundaries: 159 lines silent, 160 warn (80%), 200 lines still "Not yet truncated" (lines > 200 is over; 199-vs-200 stays UNVERIFIED, known), 20000 B warn, 25000 B warn, 25001 B over. Empty file silent; CRLF/CR-only/no-trailing-newline counted as lines; 3-byte CJK counted by bytes (25003); invalid UTF-8 fine; 60 MB single-line index 0.40 s; 2M-line index 0.14 s; MEMORY.md as directory / unreadable / missing dir -> silent rc=0.
[F22] bug, low. memory-budget.py:22 `CK_MEMORY_WARN_PCT=0` and `-5` make every non-empty index "warn" (150-line index warned at 0 and -5; `abc` falls back to 80; 150/1000 never warn early). Settles the earlier "suspected" item. Fix: clamp to 1..100 else 80.
[F23] bug, low. memory-budget.py:171 `CK_MEMORY_BUDGET=OFF` does not disable (only lowercase `off`); `OFF` over-cut index warned. Fix: `.lower()` or document exactness.
[F24] gap, low. memory-budget.py:hook() Stop branch warns only when SessionStart stored a baseline for the same session id. Stop with no baseline (SessionStart missing, state dir foreign-owned/unwritable/evicted, or no `session_id`) never warns even for an index at 250 lines (`Stop with NO SessionStart baseline, index over -> ''`; `session_id missing ... -> ''`). Fix: on Stop without baseline and level over, warn once.
[F25] bug, low. memory-budget.py:85-110 load-modify-save without lock: 12 parallel SessionStart, distinct session ids, `sessions recorded 11 of 12` (os.replace keeps the file valid, only an entry is lost).
[F26] bug, low. memory-budget.py:152 `--probe --memory-dir` with no value raises IndexError that the outer `except` turns into exit 0 with empty output (documented exit 3 = none, so a script cannot tell). Settles the earlier suspected item. Fix: validate argv.
Also confirmed: state capped at 200 sessions (5000-entry state file -> 200); default state dir `<tmpdir>/claudekit-memory-budget-<uid>`; read-only state dir does not cost the SessionStart warning.

## R2 step 2d: #152 dispatch latency (tools/disp_lat2.py; output disp_lat2.out). RECORDED, NOT JUDGED: load average was 350-470 throughout, so every number below is "suspected" inflation.
Fresh install, `bash dispatch.sh PreToolUse`, 5 runs each, wall median / CPU median (rusage children):
| profile | payload | wall | cpu |
|---|---|---|---|
| standard | NoSuchTool (the gated probe) | 933 ms | 355 ms |
| standard | Bash ls | 7824 ms | 2981 ms |
| standard | Bash git commit | 6852 ms | 3325 ms |
| standard | Read | 2753 ms | 1276 ms |
| standard | Edit | 5898 ms | 3153 ms |
| standard | Task | 2008 ms | 1360 ms |
| strict | NoSuchTool | 497 ms | 323 ms |
| strict | Bash ls | 3758 ms | 2669 ms |
| strict | Bash git commit | 4040 ms | 3074 ms |
| strict | Read | 1498 ms | 1155 ms |
| strict | Edit | 3802 ms | 3018 ms |
| strict | Task (blocked by brief gate, rc=2) | 1927 ms | 1397 ms |
Gated test itself: `tests/test_hook_latency.py` on fresh = `8 passed in 7.27s` (rootdir <root>/fresh); `median_dispatch_ms()` = 354 ms (ceiling 1500). CPU time for a real Bash/Edit chain is ~8-9x the CPU time of the noop payload the gate measures (F14 stands as a design gap; the magnitude is suspected until re-measured on an idle machine).

## R2 step 3: mutation table (fresh archive, tools/mutrun.sh + mutbatch.sh; every row = `pytest -x` on the listed files, rootdir `<root>/fresh`, restored by `git checkout`, `git status` 0 lines after each)
Baseline on the unmutated fresh tree: `103 passed in 44.93s` (test_dod_stop_gate*, test_read_dedupe*, test_memory_budget_*, test_loop_detect, test_brief_contract_gate) and `test_profiles*` green (canary, earlier round). Test runner: /usr/local/bin/python3 3.12.8 + pytest 9.0.2 (the /usr/bin/python3 pytest lives in the real HOME's user site and disappears under HOME=<root>/home); `claudekit.__file__` = <root>/fresh/src/claudekit/__init__.py. Hook probes used /usr/bin/python3 3.9.6.
| id | file:guard | mutation | result |
|---|---|---|---|
| CANARY | profiles.py GUARDED_HOOKS dod-stop-gate row | delete row | RED 28 failed (round 1) |
| D1 | dod-stop-gate.py IGNORED_PARTS | -> () | RED test_dod_stop_gate.py::test_c5_non_code_edits_allow_and_notebook_path_is_read |
| D2 | AGENT_TOOLS | drop "Task" | GREEN 35 passed = GAP |
| D3 | VERIFIER_AGENTS | drop "code-reviewer" | GREEN 35 passed = GAP |
| D5 | read_tail fragment drop `lines = lines[1:]` | -> pass | GREEN 35 passed = GAP (near-equivalent: a mid-line suffix is almost never valid JSON; no test builds one) |
| D6 | _scan deadline check | -> if False | RED test_dod_stop_gate_mutants.py::test_c16_deadline_overrun_fails_open |
| D7 | notebook_path fallback | drop | RED test_c5_... |
| D8 | decide() `or test_failed` | drop | RED test_c17_failed_test_not_cleared_by_later_lint |
| D9 | minimal profile stand-down | -> False | RED test_c7_profile_gates_the_block |
| D10 | stopHookActive alias | drop | RED test_c6_stop_hook_active_allows_once |
| D11 | LINT_RUN `eslint` | drop | GREEN 35 passed = GAP |
| RD1 | read-dedupe EVERY modulo `== 0` | `== 1` | RED test_read_dedupe.py::test_hints_on_the_third_overlapping_read |
| RD2 | WRITE-CLEARS pop | -> pass | RED test_a_write_clears_the_path |
| MB1 | memory-budget level `>` | `>=` (lines and bytes) | RED test_memory_budget_followups.py::test_line_boundary_199_200_201[200-False] |
| MB2 | warn threshold `lines*100 >= ... * pct` | `>` | GREEN 20 passed = GAP (exactly-80% boundary unpinned) |
| MB3 | KEEP_SESSIONS cap | removed | GREEN 20 passed = GAP (state growth unpinned) |
| MB4 | grew() bytes clause | `or size > prev[1]` dropped | GREEN 20 passed = GAP (growth in bytes only unpinned) |
| MB5 | Stop requires grew() | dropped | RED test_memory_budget_hook.py::test_stop_nudges_only_on_growth |
| MB6 | _mine() uid check | -> True | GREEN 20 passed = GAP (cannot be pinned without a second uid; note as untestable here) |
| LD1 | loop-detect THRESHOLD 3 | 4 | RED test_third_identical_call_advises |
| LD2 | WINDOW 20 | 200 | RED test_state_bounded |
| LD3 | advised-once guard | -> True | RED test_advice_once_per_key |
| LD4 | minimal silent | -> False | RED test_minimal_profile_silent |
| LD5 | sort_keys=True | False | GREEN 8 passed = GAP (key-order insensitivity unpinned) |
| LD6 | MAX_ADVISED 50 | 5000 | RED test_state_bounded |
| BC1 | brief gate strict-only | -> if False | RED test_standard_profile_silent_exit0 |
| BC2 | EXEMPT drop plan-readiness-critic | | RED test_kit_command_briefs_pass_strict_gate |
| BC3 | CAP_RE scratchpad alternative | drop | GREEN 10 passed = GAP (scratchpad alternative unpinned) |
| BC4 | unreadable payload fail-closed | -> return 0 | RED test_malformed_payload_exit2 |
| BC5 | GATED Agent/Task | drop "Task" | GREEN 10 passed = GAP (Task spelling unpinned) |
| GH1 | GUARDED_HOOKS loop-detect row | delete | RED test_profiles.py::test_every_declaration_matches_the_hooks_own_guards |
| GH2 | GUARDED_HOOKS brief-contract-gate row | delete | RED same test |
Totals: canary + 31 rows, 20 RED, 11 GREEN gaps (D2 D3 D5 D11 MB2 MB3 MB4 MB6 LD5 BC3 BC5). Replay one: `bash tools/mutrun.sh <id> <file> '<old>' '<new>' <tests>`; all mutations are in tools/mutbatch.sh as exact old/new strings.
[G1] gap, low-medium (tests): the 11 GREEN rows above; the `Task` spelling in both dod-stop-gate (D2) and brief-contract-gate (BC5) is the most consequential (a subagent spawned through `Task` silently stops counting / being gated). Fix: add one test each (transcript with Task verifier receipt; Task payload with a bad brief).

## Findings added in R2 (continued numbering) 
[F27] gap, low. dod-stop-gate.py TEST_RUN/_failed: `pytest | tail -3` with output "3 failed" and no `is_error` / `Exit code` text is credited as a passing test run (rc=0). Pipelines mask the runner's exit status; same family as F1. Repro: tools/dod_probe.py case "pytest | tail masks fail" -> rc=0. Fix: do not count a test command whose segment is piped into another command, or require the result text to lack `FAILED|failed|error`.
[F28] enhancement, low. dod-stop-gate.py:143 `payload.get("stop_hook_active")` is truthiness, so the JSON string "false" counts as active -> rc=0 (fail open). Repro: dod_probe case "stop_hook_active string 'false'". Claude Code sends a bool, so low. Fix: `is True`.

## Dropped (did not reproduce on a fresh archive)
None of F1-F14 dropped; all reproduced. Notes: F10 is non-deterministic (one rd_probe run recorded 8 of 8, rd_race.py recorded 12/11/11/9/11 of 12). Earlier "suspected" memory-budget items (WARN_PCT=0, `--probe --memory-dir` no value) are now settled as F22 and F26. N2 (Windows plan path `C:\p\.claude\plans\x.py` still gated, rc=2) dropped as cosmetic.

## Known (still open): unchanged from earlier list, plus: `.claude.install.lock.takeover`, per-handler timeout (confirmed again: dispatch.sh header ~lines 66-76; Stop and PreToolUse entries have no `timeout`), INDEX_CUT_LINES 199-vs-200 UNVERIFIED (confirmed: line 13 comment, behaviour: 200 lines = "Not yet truncated").

## Suspected (no settled repro)
- Latency numbers above (load 350-470).
- post-tool-use.sh 8.4 s on an 8 MB payload vs 5 s timeout (wall time, loaded machine; CPU not taken) = F21.
- Real effect of an expired PostToolUse timeout inside Claude Code (cannot be executed here); only the hook-side facts were measured (F20 cost, atomic vs non-atomic state writes).
- Sidechain/subagent receipts counted in the parent (earlier item; unchanged). memory-budget transcript-path layout (`dirname(transcript)/memory`) not verified against a real Claude Code project dir. installer "60 hooks" vs docs "56" (unchanged).

## Coverage table, round 2 (supersedes the first one)
| PR | Topic | Method steps | Status |
|---|---|---|---|
| #154 | dod-stop-gate | 1,2,3,5 | tested + fresh replay of F1-F6 + mutants D1-D11 |
| #162 | require-pass | 2,3 | tested (D8 RED) |
| #167 | dod wired in settings | 1 | tested (Stop row, no timeout = known) |
| #168 | GUARDED_HOOKS + exact-case | 2,3 | tested (canary, GH1/GH2 RED, spelling matrix) |
| #169 | brief-contract-gate / loop-detect | 1,2,3 | tested R2 (matrix, dispatch wiring, BC1-BC5, LD1-LD6, GH1-GH2) |
| #153 | read-dedupe | 1,2,3 | tested + fresh replay of F7-F12 + RD1/RD2 |
| #164, #166 | advisory timeouts / wiring | 1,4 | tested R2: per-hook runtime vs timeout, state-write atomicity; actual Claude Code kill not executable -> suspected |
| #111, #113, #118 | memory-budget | 2,3 | tested R2 (boundaries, empty/huge/unicode/CRLF, env knobs, Stop logic, state dir, concurrency) + MB1-MB6 |
| #106, #114 | wiring / fail-closed inventory | 1 | partial: tests green in baseline; not re-audited in R2 |
| #152 | dispatch latency | 2,4 | measured R2 (table), not judged; gate test 8 passed |
Still untested: sidechain accounting with a real transcript, #106/#114 inventory beyond the green suite, `ck profile` output for read-dedupe (F7), docs hook counts, Windows/bash-3.2 paths.
