# Implementation Plan: CE stop/state hooks, part B (read-dedupe, loop-detect, memory-budget, batch-reads-nudge)

Tier: 3

Files: `.claude/hooks/read-dedupe.py`, `.claude/hooks/loop-detect.py`, `.claude/hooks/memory-budget.py`, `.claude/hooks/batch-reads-nudge.py`, `tests/audit_state_helpers.py`, `tests/test_read_dedupe_audit.py`, `tests/test_loop_detect_audit.py`, `tests/test_memory_budget_audit.py`, `tests/test_memory_budget_audit_validation.py`, `tests/test_memory_budget_audit_gaps.py`, `tests/test_read_dedupe_audit_race.py`, `tests/test_batch_reads_nudge_audit.py`, `changelog.d/fix-ce-stop-hooks-state.md`

## Status / next step
- **Status:** ready for review (draft 2; nothing implemented)
- **Next step:** Step 0 (capture), then Step 1
- **Step map:** Step 0 -> 46-52; Step 1 -> 53-67; Step 2 -> 68-79; Step 3 -> 80-94; Step 4 -> 95-111; Step 5 -> 112-126; Step 6 -> 127-140; Step 7 -> 141-155; Step 8 -> 156-166; Step 9 -> 167-177; Step 10 -> 178-184; Step 11 -> 185-190. Rules 13-17, scope 29-37. Progress lives in the handoff, not here.
- **Open owner decisions:** A-F9a (settings.json matcher); MB6 (needs a second uid); A-F22 reject-to-default vs clamp (Step 7); failed-Read payload outcome (Step 0)

## Agreed rules checked

MEASURED 2026-12-15 by the main session from this worktree: `ck decide match --path <f>` for every source file on `Files:` (read-dedupe.py, loop-detect.py, memory-budget.py, batch-reads-nudge.py) printed nothing, rc 0, so no project or global rule is path-scoped to them. `ck decide match --text` probes ("Stop hook definition of done test command config", "parallel tests lock timeout memory budget", "full suite on the Pro one at a time") return only G-034 (games tests: n/a, not games) and G-036 (independent work in parallel; full suites one at a time per G-035): both are run-process rules and this plan follows them (targeted tests per step, one full suite per branch run by the parent). G-040 applies (300-line source / 200-line test caps, no module-level mutable state, one helper for repeated checks) and is handled in the steps. G-041, G-042, G-019: not touched. No active rule is contradicted.

Phase 0 searches (MEASURED, same day): `review-record.py rejections search "memory budget lock"` -> 4 word-level matches (agent-memory-learning, e2e-lane-a, iron-law-enforcement-hook, reflection-lifecycle-gates), none about these hooks; `"read dedupe"` -> 4 (e2e-lane-a, fleet-a2b-d1-d3, review-panel-fixes x2), none about read-dedupe. `knowledge-ledger.py search "memory budget lock"` -> no match; `"read dedupe"` -> 2 word matches (e.g. reflection-8e1ccdb77537, wontfix, about research caches): not related.

## Design precheck (Phase 0)
Ownership model: each hook owns ONE small per-session state file and does read-modify-write on it with no lock (read-dedupe `.claude/hooks/.state/read-dedupe-<s>.json`; loop-detect `.claude/runtime/loop-detect-<s>.json`; memory-budget `$TMPDIR/claudekit-memory-budget-<uid>/state.json`). All three are advisory: a lost update only delays or repeats a hint, never blocks. The value of this change sits in exactly the four hook files plus their tests; `atomic_io.py` (`.claude/operations/scripts/atomic_io.py:116`, `locked_update`) is consumed unchanged, so it is deliberately NOT in `Files:`. `settings.json` is owner-only and is not touched (A-F9a is written up, not fixed). batch-reads-nudge has the same lock-free streak file (`batch-reads-nudge.py:128-147`) but the audit row does not list it; it stays out of scope (see Out of scope).

(Superseded: the Phase 0 searches were run and are recorded on line 17.)

Discovery cap note: all cites below were re-checked by Read/Grep in `/Users/omarmokhtar/IdeaProjects/claudekit-ce-stop-hooks` (the worktree "W") during this run.

## Overview
Fix the low-severity state-hook findings of the CE audit: the read-dedupe env switch (A-F8), failed reads counted as reads (A-F9b), lock-free read-modify-write in three hooks (A-F10, A-F18, A-F25), a superlinear `shlex.split` in batch-reads-nudge (A-F20), three memory-budget input-validation bugs (A-F22, A-F23, A-F26), and pin four test gaps (LD5, MB2, MB3, MB4) with mutant-killing tests. Every behavior change gets a red-then-green test; every gap test names the mutant it kills.

## Scope
- **In scope:** A-F8, A-F9b, A-F10, A-F18, A-F20, A-F22, A-F23, A-F25, A-F26, LD5, MB2, MB3, MB4; their tests; one changelog fragment.
- **Out of scope / written up as owner items (NOT fixed):**
  - **A-F9a (owner):** a Bash `sed -i` between two reads is not seen as an edit because Bash never reaches the hook. The PostToolUse matcher is `Read|Edit|Write|MultiEdit|NotebookEdit` (`.claude/settings.json:211`, command at `:215`). Fix = add `Bash` to that matcher AND teach the hook to treat a Bash write as a write; the matcher edit is owner-only (`! <command>`). Until then the false hint remains possible and is cheap (one advisory line, `CK_NO_READ_DEDUPE=1` silences it).
  - **MB6 (owner):** the `_mine()` uid check (`memory-budget.py:81-82`) cannot be pinned by a test without a second uid (a foreign-owned dir/file). No test is added. Behavior stays as is.
  - batch-reads-nudge streak-file race (`batch-reads-nudge.py:128-147`): same lock-free pattern, not in the audit rows; an under-count only delays a nudge. Mention only; no change.
  - `--event` with no value in `memory-budget.py:178` raises IndexError that `main` swallows (`:186`), so it exits 0 silently: not in the rows, left as is.
  - Existing `read_dedupe_helpers.run_hook` and `test_session_model_argv.py`-style helpers do not set `ECC_HOOK_PROFILE`; they are not edited. All NEW tests set it explicitly.

## Prerequisites
- Branch/worktree: `/Users/omarmokhtar/IdeaProjects/claudekit-ce-stop-hooks` (batch 3). plan-gate needs this plan reviewed and recorded before any Tier 3 edit.
- Python 3.9-compatible code only (`from __future__` not needed; no `X | Y` types, no match statements).
- No bare `git stash`. A red check = copy the file to the scratchpad (`cp`), apply the fix, then `cp` back or `git diff > <scratch>/step.patch` and `git apply -R` it; both leave the work intact.
- Locking design (settled): each of the three hooks loads `atomic_io.locked_update` BY PATH (no kit import, so the hooks stay copyable), falls back to today's unlocked write when the module is absent; lock timeout 2.0 s by default (PostToolUse timeout is 5 s, `settings.json:196`/`:216`), overridable by `CK_STATE_LOCK_TIMEOUT` (float seconds, clamped to 0.1-30, any parse error -> 2.0; read by the one shared loader each hook copies) so the parallel tests can run with 30 s and never lose an update to a timeout on a loaded runner; the hint is computed INSIDE the locked function so a failed save still emits it (`tests/test_read_dedupe.py:115` pins this).

## Implementation Steps

### Step 0: Capture the failed-Read payload (UNVERIFIED shape; no repo edit)
- **File:** none written in the repo (scratch only: `<scratch>/failed-read/`; `<scratch>` = the implementer's own session scratchpad, never another session's or `/tmp`)
- **Action:** Observe
- **Description:** A-F9b depends on what `tool_response` looks like for a Read that fails, and on whether PostToolUse fires at all for a failed tool (newer Claude Code routes failures to a separate `PostToolUseFailure` event). Neither is confirmed: no test or fixture in W carries a failed-Read payload (`tool_response` appears only in `test_batch_reads_nudge.py:177`, `test_output_filter.py:40`, `test_untrusted_ingest_gate.py:125`, all successful shapes). The earlier probe `A/tools/rd_probe.py` case 8 was not re-read: UNVERIFIED.
- **Details:** In the scratch dir create `.claude/settings.json` registering a PostToolUse and a PostToolUseFailure hook (matcher `Read`) whose command is `cat >> <scratch>/failed-read/payloads.jsonl`. Run a one-shot session in that dir: `claude -p "Use the Read tool on /nonexistent/zz.txt, then answer done" --allowedTools Read` (no `--dangerously-skip-permissions`, hard rule 3). If the headless run is blocked, hand the owner the exact `! <command>`. Record in the handoff: (a) does PostToolUse fire; (b) the exact `tool_response` JSON (type, keys, string prefix).
- **Done when:** the handoff names one of three outcomes: A = PostToolUse fires with shape X (Step 3 matches X exactly, test uses X); B = only PostToolUseFailure fires (A-F9b is NOT REPRODUCIBLE: no code change, Step 3 shrinks to a pinning test, row closed with the captured evidence); C = could not capture (Step 3 ships the tolerant matcher, test labeled `UNVERIFIED shape`, row stays "UNVERIFIED" in the changelog wording). (~10 min)

### Step 1: Shared test helper
- **File:** `tests/audit_state_helpers.py`
- **Action:** Create
- **Description:** One helper module (G-040: one helper for repeated setup; no module-level mutable state) used by the four new test files. Sets `ECC_HOOK_PROFILE` itself.
- **Details:** Functions, each <= 25 lines:
  - `hook_env(project, **extra)`: `dict(os.environ)` minus every `CK_*` switch the hooks read (`CK_NO_READ_DEDUPE`, `CK_NO_READ_NUDGE`, `CK_MEMORY_*`), plus `ECC_HOOK_PROFILE="standard"`, `CLAUDE_PROJECT_DIR=str(project)`, then `extra` (values `str`).
  - `run_py(script, stdin, env, args=(), cwd=None)`: `subprocess.run([sys.executable, str(script), *args], input=stdin, capture_output=True, text=True, env=env, timeout=60)`.
  - `run_parallel(script, payloads, env, args=())`: start all `Popen` first, then `communicate()` each; return the list of `CompletedProcess`-like results (returncode, stdout, stderr). Used for the >= 16-process race tests.
  - `mutant_copy(hook, directory, old, new)`: copy `hook` into `directory` with `old` -> `new`; `assert src.count(old) == 1, "mutant anchor drifted: %r" % old` (anchors must stay unique) and `assert out != src`. The copy has no `../operations/scripts/atomic_io.py` sibling, so it also doubles as the "locking absent" mutant (fallback path).
  - `plain_copy(hook, directory)`: same without a replacement (the "no lock available" variant).
  - `load_atomic_io()`: `importlib.util.spec_from_file_location("atomic_io_t", REPO/".claude/operations/scripts/atomic_io.py")`.
  - `hold_lock(target, seconds)`: context manager over `atomic_io.file_lock(target, 5.0)` (the test process holds the flock; the hook subprocess must wait).
  - `REPO = Path(__file__).resolve().parents[1]` and `HOOKS = REPO/".claude"/"hooks"`.
- **Done when:** `python3 -c "import sys; sys.path.insert(0,'tests'); import audit_state_helpers"` exits 0; `ruff check tests/audit_state_helpers.py` clean. (~10 min)

### Step 2: A-F8, `CK_NO_READ_DEDUPE` any non-empty value silences the hook
- **File:** `.claude/hooks/read-dedupe.py`, test `tests/test_read_dedupe_audit.py`
- **Action:** Modify / Create
- **Cite:** `read-dedupe.py:156` `if os.environ.get("CK_NO_READ_DEDUPE"):` (re-checked). Docs at `:16` say `CK_NO_READ_DEDUPE=1` silences; the hint text at `:127` says the same. Existing test only uses `"1"` (`tests/test_read_dedupe.py:79`), so "0" is unpinned.
- **Root cause:** truthiness test on a string: `"0"`, `"false"`, `" "`... are all truthy, so a user writing `CK_NO_READ_DEDUPE=0` to keep the hint ON silences it.
- **Fix:** `if os.environ.get("CK_NO_READ_DEDUPE") == "1":` (same convention batch-reads-nudge already uses: `batch-reads-nudge.py:151`). Behavior change to state in the changelog: values other than `1` (for example `true`) no longer silence.
- **Test (red -> green):** `test_no_read_dedupe_zero_does_not_silence`: with env `CK_NO_READ_DEDUPE=0` run three overlapping `Read` calls of one path (via `run_py` + `hook_env`, project = `tmp_path`), assert the third call's stdout JSON `hookSpecificOutput.additionalContext` contains the path. Also `test_no_read_dedupe_one_still_silences` (value `"1"`: no stdout on read 3). Red before the fix (stdout empty on read 3), green after.
  Command: `ECC_HOOK_PROFILE=standard python3 -m pytest tests/test_read_dedupe_audit.py -q -k no_read_dedupe`
- **Red check without stash:** `cp .claude/hooks/read-dedupe.py <scratchpad>/rd.orig` before editing; run the command on the original (fails), edit, run again (passes). To re-check later: `git diff -- .claude/hooks/read-dedupe.py > <scratchpad>/f8.patch; git apply -R <scratchpad>/f8.patch`, run, `git apply <scratchpad>/f8.patch`.
- **Mutant killed (extra):** `mutant_copy(read-dedupe, ..., '== "1"', '')` is not a clean edit, so use `('os.environ.get("CK_NO_READ_DEDUPE") == "1"', 'os.environ.get("CK_NO_READ_DEDUPE")')`: the `"0"` test must fail on it. Anchor appears once.
- **Done when:** both tests green; `tests/test_read_dedupe.py` and `tests/test_read_dedupe_mutants.py` still green (their 8 anchors are untouched). (~10 min)

### Step 3: A-F9b, failed Read counted as a read (shape UNVERIFIED, depends on Step 0)
- **File:** `.claude/hooks/read-dedupe.py`, test `tests/test_read_dedupe_audit.py`
- **Action:** Modify / Create
- **Cite:** `read-dedupe.py:140-152` `_classify` returns `("read", key, _range(...))` for any Read payload; it never looks at `payload["tool_response"]`. `observe` `:116-119` then counts the read.
- **Root cause:** the hook counts a Read that returned an error (file missing, permission, too large) as content "already in context", so a retry loop on a failing Read produces a "you read this 3 times, use it" hint about content the model never received.
- **Fix (by Step 0 outcome):**
  - A: add `_failed(payload)` matching exactly the captured shape; `_classify` returns None when it is true for a Read.
  - C (tolerant matcher): `tool_response` is a dict with truthy `is_error` or a truthy `error` key, OR a str that starts with `File does not exist` or `<tool_use_error>`. Write nothing else (no generic "Error" prefix: it would suppress hints on real files that begin with that word).
  - B: no code change; test only pins that payloads with `is_error` are not counted if they ever arrive (keep the matcher from outcome C only if cheap; otherwise drop the step and record the closure evidence).
  Keep the helper <= 12 lines.
- **Test (red -> green):** `test_failed_reads_do_not_count` (and `..._tolerant_shapes` marked `UNVERIFIED shape` in its docstring when outcome C): feed 3 identical Read payloads each carrying `"tool_response": {"is_error": True, ...}` (and the str forms); assert no hint on call 3 and the state file has `reads` absent/0. Second test `test_successful_dict_response_still_counts`: 3 reads with `tool_response` = a normal dict (`{"type": "text", "file": {"content": "x"}}`) STILL hint on call 3 (guards over-matching). Red before (hint on call 3), green after.
  Command: `ECC_HOOK_PROFILE=standard python3 -m pytest tests/test_read_dedupe_audit.py -q -k failed_reads`
- **Mutant killed (extra):** anchor `    if tool in READ_TOOLS:\n        return "read", key, _range(tool_input)` is replaced by the same text minus the failed-check wiring (implementer picks the exact unique anchor after writing the fix; assert `count == 1`).
- **Done when:** both tests green; hints still fire on ordinary payloads that have no `tool_response` key at all (existing tests send none). (~15 min)

### Step 4: A-F10, locked read-modify-write in read-dedupe
- **File:** `.claude/hooks/read-dedupe.py`, tests `tests/test_read_dedupe_audit_race.py` (Create; both Step 4 tests live there so `tests/test_read_dedupe_audit.py` stays under the 200-line cap)
- **Action:** Modify / Create
- **Cite:** `read-dedupe.py:167-169` `state = _load(path)` / `note = observe(state, *call)` / `_save(path, state)`; `_load` `:67-75`, `_save` `:78-87`.
- **Root cause:** two parallel PostToolUse processes (parallel tool calls in one assistant turn) both load the same file, each adds its own read, the later `os.replace` wins and drops the other: 7 of 8 parallel reads were lost in the audit run (observed; probabilistic).
- **Fix:**
  1. Add `_locked_update()` (<= 12 lines): `importlib.util.spec_from_file_location` on `os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "operations", "scripts", "atomic_io.py")`; return `module.locked_update` or None on any import failure (hook stays standalone). Add `import importlib.util` at the top; extend the docstring line "written atomically" with "under a lock when atomic_io is installed".
  2. Split `_load` into `_state_from_text(text)` (the existing validation, returns `{"paths": {}}` on bad/None) and `_load(path)` (read file, call it) so the unlocked fallback is byte-for-byte today's behavior.
  3. In `main` replace lines 167-169 with `note = _record(path, call)`: `_record` does `os.makedirs(dirname, exist_ok=True)`; if `_locked_update()` is None -> old load/observe/save sequence; else `box = {}` and `fn(text)`: `state = _state_from_text(text); box["note"] = observe(state, *call); return json.dumps(state)`; call `locked_update(path, fn, 2.0)`; `except TimeoutError: return ""` (skip silently: only a delayed hint); `except OSError: pass` (the note is already in `box`; a read-only state dir must not cost the hint, per `tests/test_read_dedupe.py:115`); return `box.get("note", "")`.
  Keep `observe`, `_envelope`, `_emit`, and the anchored lines of `tests/test_read_dedupe_mutants.py` (`THRESHOLD = 2`, `EVERY = 3`, `paths.pop(key, None)  # WRITE-CLEARS`, the overlap return, `session = _safe(payload.get("session_id"))`, the `_envelope` write, `sys.exit(main())`, `MAX_ROWS = 20`) unchanged.
- **Test (red -> green):**
  - Deterministic: `test_held_lock_blocks_the_update_then_skips`: create the project, take `hold_lock(state_path)` in the test process, run the real hook once (a Read payload), assert `returncode == 0`, `stderr == ""`, elapsed >= 1.5 s (waited for the 2 s timeout), and the state file does NOT exist / is unchanged (skipped silently). Red before: the unlocked hook writes immediately (file exists, elapsed ~0). Mutant killed: the hook copied without atomic_io (`plain_copy`) must FAIL this test, pinning that the lock is really taken.
  - Statistical: `test_parallel_reads_are_all_recorded`: 16 parallel `run_parallel` Read calls on the same path/session (different ranges so overlaps do not matter), then read the state: `reads == 16`. ONE trial, run with `CK_STATE_LOCK_TIMEOUT=30` so no writer can time out, marked `@pytest.mark.serial`. Post-fix it is deterministic (the lock serializes the writers and no wait can expire); pre-fix the observed 7/8 loss makes it red, but that red is probabilistic and is labeled so in the docstring: the gating red-before proof is the deterministic held-lock test above. Lives in `tests/test_read_dedupe_audit_race.py` (Step 4's two race tests), so `tests/test_read_dedupe_audit.py` keeps only Steps 2-3 and both stay under 200 lines.
  - Regression: existing `test_hint_still_emitted_when_the_save_fails` stays green (hint computed inside `fn`).
  Command: `ECC_HOOK_PROFILE=standard python3 -m pytest tests/test_read_dedupe_audit_race.py tests/test_read_dedupe.py tests/test_read_dedupe_mutants.py -q`
- **Done when:** all green; the unlocked fallback verified by running the mutants file (its copies live in tmp dirs without atomic_io). (~25 min)

### Step 5: A-F18, locked read-modify-write in loop-detect (+ LD5 gap test)
- **File:** `.claude/hooks/loop-detect.py`, test `tests/test_loop_detect_audit.py`
- **Action:** Modify / Create
- **Cite:** `loop-detect.py:54-65` (`path`, `_load`, window append, advised append, `os.makedirs`, `open(path, "w")`); `_load` `:35-45`; `_key` `:24-26` (LD5 anchor `sort_keys=True`, once).
- **Root cause:** same lost update as A-F10: 9 of 12 parallel calls lost in the audit run. Extra effect here: two racers can both see "third identical call, not yet advised" and both emit the advice, or both lose it.
- **Fix:** same `_locked_update()` loader (copy; hooks must stay standalone-copyable: duplication of one 10-line loader is accepted, noted in Code Quality). In `advise` compute `note` INSIDE `fn(text)`: parse text via a new `_state_from_text(text)` (the existing `_load` validation), append the key, decide `note`, return `json.dumps(state)`; call `locked_update(path, fn, 2.0)`; `TimeoutError` -> return None (silent); `OSError` -> still return `box["note"]`. Unlocked fallback = today's code path. `os.makedirs` before the call. Update the module docstring state line.
- **Test (red -> green):**
  - `test_parallel_identical_calls_advise_exactly_once`: 6 parallel identical calls (same tool_input) -> exactly one stdout advice across the 6 results, and `state["calls"]` has 6 entries. One trial with `CK_STATE_LOCK_TIMEOUT=30`, `@pytest.mark.serial`; post-fix deterministic because the lock serializes them and no wait can expire. Red before: 0 or >= 2 advices or fewer than 6 recorded calls.
  - `test_parallel_distinct_calls_are_all_recorded`: 16 parallel calls with distinct commands -> 16 entries in `calls` (WINDOW is 20); one trial, `CK_STATE_LOCK_TIMEOUT=30`, `@pytest.mark.serial`.
  - `test_held_lock_skips_silently` (deterministic red/green as in Step 4; `plain_copy` mutant red).
  - **LD5 gap:** `test_key_order_does_not_change_the_key`: three calls alternating `{"a": 1, "b": 2}` / `{"b": 2, "a": 1}` / `{"a": 1, "b": 2}` (send raw JSON strings so the key order really differs on the wire) -> the third call advises. **Mutant killed:** `mutant_copy(hook, tmp, 'sort_keys=True', 'sort_keys=False')`: with it the keys differ (A,B,A -> counts 2 and 1), no advice, test red.
  Every test passes `ECC_HOOK_PROFILE=standard` via `hook_env` (loop-detect is silent under `minimal`, `loop-detect.py:69`).
  Command: `ECC_HOOK_PROFILE=standard python3 -m pytest tests/test_loop_detect_audit.py tests/test_loop_detect.py -q`
- **Done when:** green; existing `test_loop_detect.py` green. (~25 min)

### Step 6: A-F25, locked state update in memory-budget (Stop nudge atomic)
- **File:** `.claude/hooks/memory-budget.py`, test `tests/test_memory_budget_audit.py`
- **Action:** Modify / Create
- **Cite:** `memory-budget.py:85-96` `load_state`, `:99-112` `save_state`, `:124-129` `_remember`, `:145-148` the Stop path (`grew(load_state().get(session), ...)` then `_remember`). Docstring `:6` "no kit imports" (stays true: atomic_io is loaded by path, optional).
- **Root cause:** `save_state` loads the whole `state.json` (all sessions), sets one key, rewrites: parallel sessions overwrite each other (11 of 12 lost in the audit run). The Stop path also decides "grew" from one read and saves in another step, so two Stop hooks can both nudge.
- **Fix:** keep `load_state()`, `grew()` and `_mine()` intact (tests and mutants anchor on them). Change `save_state(session, lines, size)` to `save_state(session, lines, size, only_if_grew=False)` returning bool: after `os.makedirs(base, 0o700)`, `_mine(base)` and `chmod` (unchanged lines `:101-104`), `trusted = os.path.isfile(path) and _mine(path)`; build `fn(text)`: `state = json.loads(text) if trusted and text else {}` (malformed or non-dict -> `{}`, same as `load_state`); `prev = state.get(session)`; `box["grew"] = grew(prev, lines, size)`; if `only_if_grew and not box["grew"]`: return None (no write); `state.pop(session, None)`; `state[session] = [lines, size]`; keep the line `state = dict(list(state.items())[-KEEP_SESSIONS:])` EXACTLY once; return `json.dumps(state)`. Lock via the by-path `locked_update(state_path, fn, 2.0)`; `TimeoutError` -> return False; no atomic_io -> today's unlocked sequence. Keep `os.chmod` semantics; the old tmp-file write moves into atomic_io (`atomic_write_text`). Then `hook()`: SessionStart keeps `_remember(...)` (-> `save_state`); Stop becomes `if lvl == "ok": return None` then `if not _remember_if_grew(session, lines, size): return None` then the same `systemMessage`. `_remember` wrapper keeps its `except Exception` (silent-failure residue path already listed in `tests/test_silent_failure_lint.py:50`).
- **Test (red -> green):**
  - `test_parallel_session_starts_are_all_recorded`: 16 parallel SessionStart processes with distinct `session_id`s sharing `CK_MEMORY_STATE_DIR=tmp/state` and a 170-line index (level warn, so each also emits) -> `state.json` has all 16 keys. One trial, `CK_STATE_LOCK_TIMEOUT=30`, `@pytest.mark.serial`; red before (lost updates; probabilistic, labeled, the held-lock test is the gating red).
  - `test_parallel_stops_nudge_exactly_once`: record a baseline (SessionStart on a 170-line index), grow the index by 5 lines, run 8 parallel Stop hooks for the same session with `CK_STATE_LOCK_TIMEOUT=30` -> exactly one `systemMessage` in the 8 outputs. Post-fix deterministic; red before (several nudge).
  - `test_held_lock_skips_silently` + `plain_copy` mutant (same shape as Step 4; here: SessionStart with the lock held leaves `state.json` untouched and still exits 0).
  Helpers local to this file build indexes with `index(tmp_path, lines, width=10)`-style writes (do not import the other test module's helpers; put the small shared pieces in `audit_state_helpers`).
  Command: `ECC_HOOK_PROFILE=standard python3 -m pytest tests/test_memory_budget_audit.py tests/test_memory_budget_hook.py tests/test_memory_budget_followups.py -q`
- **Done when:** all green, including the existing `test_stop_nudges_only_on_growth`, `test_malformed_state_ignored`, `test_state_only_under_state_dir_mode_0700`. (~35 min)

### Step 7: A-F22, A-F23, A-F26 memory-budget input validation
- **File:** `.claude/hooks/memory-budget.py`, test `tests/test_memory_budget_audit_validation.py` (Create)
- **Action:** Modify / Create
- **Cites (re-checked):** `warn_pct` `:20-24`; `CK_MEMORY_BUDGET` compare `:171` `if os.environ.get("CK_MEMORY_BUDGET") == "off":`; `probe` `:152` `flag = argv[argv.index("--memory-dir") + 1] if "--memory-dir" in argv else None`.
- **Root causes / fixes:**
  - A-F22: `CK_MEMORY_WARN_PCT=0` or negative: `lines * 100 >= INDEX_CUT_LINES * pct` is true for every index, so every session warns. Fix in `warn_pct`: after `int(...)`, `return value if 1 <= value <= 100 else 80`. DECISION for the owner (open, default chosen): out-of-range values fall back to the default 80 rather than being clamped; the audit row says "clamp 1..100", but a clamp of 0 to 1 would still warn on any index of 2 or more lines, which is the same bug in milder form. If the owner wants a literal clamp it is a one-line change (`min(100, max(1, value))`) and the tests below change expectations for 0/-5.
  - A-F23: `CK_MEMORY_BUDGET=OFF` / ` off` does not disable. Fix: `(os.environ.get("CK_MEMORY_BUDGET") or "").strip().lower() == "off"`.
  - A-F26: `--probe --memory-dir` with no value raises IndexError; the `--probe` branch (`:168-169`) is outside `main`'s try, but the `__main__` wrapper (`:192-195`) swallows it and exits 0 with nothing printed (audit: `A/tools/mb_probe.py`, not re-read, UNVERIFIED; the code path is verified by reading). Fix: in `probe` compute `flag` via a helper `_flag_value(argv)` that returns the next argv item only when it exists and does not start with `--`; when `--memory-dir` is present without a value, `print("usage: memory-budget.py --probe [--memory-dir DIR] [--json]", file=sys.stderr)` and `return 2`.
- **Tests (red -> green), each with an exact assertion:**
  - (Depends on the open owner pick A-F22, fall back to 80 vs clamp to 1-100: the plan implements fall-back-to-80 and the test docstring says so; if the owner picks clamp, only this parametrization's expectations change.) `test_warn_pct_out_of_range_falls_back_to_default[0|-5|101|abc]`: with `CK_MEMORY_WARN_PCT=<v>`, SessionStart on a 10-line index (`~100 bytes`) is silent (no `additionalContext`) and on a 160-line index warns. Red before for `0`/`-5` (10-line index warns).
  - `test_budget_off_is_case_and_space_insensitive[OFF|Off| off ]`: over-the-cut index (201 lines) with `CK_MEMORY_BUDGET=<v>` -> exit 0 and empty stdout; the control with `CK_MEMORY_BUDGET=on` emits. Red before.
  - `test_probe_memory_dir_without_value`: `memory-budget.py --probe --memory-dir` -> `returncode == 2`, stderr contains `usage`, stdout empty; plus `--probe --memory-dir --json` (value looks like a flag) -> rc 2. Red before (rc 0/uncaught).
  Command: `ECC_HOOK_PROFILE=standard python3 -m pytest tests/test_memory_budget_audit_validation.py -q -k "warn_pct or budget_off or probe"`
- **Done when:** green; `tests/test_memory_budget_hook.py::test_off_switch` and `::test_probe_found_and_not_found` still green. (~20 min)

### Step 8: MB2, MB3, MB4 gap tests (no source change)
- **File:** `tests/test_memory_budget_audit_gaps.py`
- **Action:** Create `tests/test_memory_budget_audit_gaps.py` (pre-split: Step 6 race tests live in `tests/test_memory_budget_audit.py`, Step 7 validation tests in `tests/test_memory_budget_audit_validation.py`, Step 8 gap tests here; shared index/state builders in `audit_state_helpers.py`; each file <=200 lines).
- **Gaps and mutants (anchors checked in W, each appears once):**
  - **MB2** boundary at exactly 80%: `test_warn_boundary_is_inclusive`: SessionStart on a 160-line index (`160 * 100 == 200 * 80`) emits the "near the cut" message; on 159 lines it is silent. **Mutant killed:** `mutant_copy(hook, tmp, "lines * 100 >= INDEX_CUT_LINES * pct", "lines * 100 > INDEX_CUT_LINES * pct")` (cite `:37`): the 160-line case goes silent, test red. Use width 10 so bytes stay far below 25000.
  - **MB3** `KEEP_SESSIONS` cap: `test_state_is_capped_at_keep_sessions`: pre-seed `state.json` (dir mode 0700, file owned by the test uid) with 250 entries `{"s%d" % i: [1, 1]}`, run ONE SessionStart for session `new` on a 160-line index; assert `len(state) <= 200`, `"new" in state`, and `"s0" not in state` (oldest dropped), `"s249" in state`. **Mutant killed:** `mutant_copy(hook, tmp, "state = dict(list(state.items())[-KEEP_SESSIONS:])", "state = dict(list(state.items()))")` (cite `:108`): state keeps 251, test red.
  - **MB4** byte growth alone nudges: `test_stop_nudges_when_only_bytes_grew`: SessionStart on a 170-line index of width 10; rewrite the same 170 lines at width 12 (lines unchanged, bytes bigger, still level warn); Stop emits a `systemMessage`. **Mutant killed:** `mutant_copy(hook, tmp, "lines > prev[0] or size > prev[1]", "lines > prev[0]")` (cite `:120`): Stop silent, test red.
  Each gap test also asserts the mutant is rejected: a parametrized `test_mutants_are_caught[mb2|mb3|mb4]` runs the same scenario function against the real hook (must pass) and the mutant copy (must fail), the pattern of `tests/test_read_dedupe_mutants.py:75-79`. `mutant_copy` asserts the anchor count is 1, so a later edit that duplicates an anchor fails loudly instead of silently surviving.
  Command: `ECC_HOOK_PROFILE=standard python3 -m pytest tests/test_memory_budget_audit_gaps.py -q -k "boundary or capped or only_bytes or mutants"`
- **Done when:** the 3 scenarios pass on the real hook and fail on their mutants. (~25 min)

### Step 9: A-F20, cap command length before `shlex.split`
- **File:** `.claude/hooks/batch-reads-nudge.py`, test `tests/test_batch_reads_nudge_audit.py`
- **Action:** Modify / Create
- **Cite:** `batch-reads-nudge.py:66` (`words = shlex.split(segment, posix=True)` in `_first_word`) and `:91` (`words = shlex.split(seg, posix=True)` in `is_read_only`, whose body starts `:80-83`). Measured in the audit (`A/tools/cpu_scale.py`, owner checkout, not re-read here: UNVERIFIED in this run): 0.87 s CPU at 100k chars, 2.33 s at 200k, so the 5 s PostToolUse timeout is reachable on a large pasted command.
- **Root cause:** `shlex.split` over the whole segment is superlinear and nothing bounds the input.
- **Fix:** module constant `MAX_COMMAND = 20000` near `SPLIT` (`:54`); first statement after the type check in `is_read_only`: `if len(command) > MAX_COMMAND: return False` (an unclassifiable command counts as work, so the streak resets: the hook only under-fires). `_first_word` is only reached through `is_read_only`, so one guard covers both cites.
- **Test (red -> green):** `test_oversize_command_is_not_split`: load the hook as a module with `importlib.util.spec_from_file_location("brn", HOOK)`; `monkeypatch.setattr(module.shlex, "split", boom)` where `boom` raises `AssertionError("shlex.split called")`; assert `module.is_read_only("echo " + "y" * 200000) is False`. Deterministic (no timing). Red before: the guard is absent so `boom` fires. Boundary pair: `module.is_read_only("cat " + "a" * (MAX_COMMAND - 4))` is True (length exactly `MAX_COMMAND`) and `+ "a"` is False. End-to-end: run the hook once with a 200000-char command via `run_py`: `returncode == 0`, empty stderr, and the streak state resets (no nudge). Uses `monkeypatch`; sets `ECC_HOOK_PROFILE=standard` in the subprocess env.
  Command: `ECC_HOOK_PROFILE=standard python3 -m pytest tests/test_batch_reads_nudge_audit.py tests/test_batch_reads_nudge.py -q`
- **Mutant killed (extra):** `mutant_copy(hook, tmp, "if len(command) > MAX_COMMAND:", "if False:")` makes the `boom` test fail.
- **Done when:** green; existing `test_batch_reads_nudge.py` green. (~15 min)

### Step 10: Changelog fragment
- **File:** `changelog.d/fix-ce-stop-hooks-state.md`
- **Action:** Create
- **Description:** Format per `changelog.d/README.md` (fragments start with a `### Section` heading; see `changelog.d/ce-advisory-timeouts.md:1`).
- **Details:** `### Fixed` bullets: read-dedupe `CK_NO_READ_DEDUPE` now silences only on `1`; failed reads not counted (state the Step 0 outcome and keep the word UNVERIFIED if outcome C); read-dedupe, loop-detect and memory-budget serialize their state update under `atomic_io.locked_update` (2 s timeout, fallback to the old write when absent, hint decided inside the lock); batch-reads-nudge no longer `shlex.split`s commands over 20000 characters; memory-budget: `CK_MEMORY_WARN_PCT` outside 1..100 uses 80, `CK_MEMORY_BUDGET=OFF` disables, `--probe --memory-dir` without a value exits 2 with usage. `### Docs`/`### Known gaps` line: A-F9a (Bash `sed -i`) needs a settings matcher and MB6 needs a second uid: owner items, unchanged.
- **Done when:** `python3 scripts/build-changelog.py --check` exits 0. (~5 min)

### Step 11: Full validation and handoff
- **File:** none written
- **Action:** Verify
- **Details:** run, in order, `ECC_HOOK_PROFILE=standard python3 -m pytest tests/test_read_dedupe_audit.py tests/test_loop_detect_audit.py tests/test_memory_budget_audit.py tests/test_memory_budget_audit_validation.py tests/test_memory_budget_audit_gaps.py tests/test_read_dedupe_audit_race.py tests/test_batch_reads_nudge_audit.py tests/test_read_dedupe.py tests/test_read_dedupe_mutants.py tests/test_loop_detect.py tests/test_memory_budget_hook.py tests/test_memory_budget_followups.py tests/test_batch_reads_nudge.py tests/test_silent_failure_lint.py tests/test_advisory_hook_timeouts.py -q`; `ruff check src/ tests/ scripts/ .claude/operations/scripts/`; `mypy`; `python3 scripts/check-silent-failure.py .claude/hooks/read-dedupe.py .claude/hooks/loop-detect.py .claude/hooks/memory-budget.py .claude/hooks/batch-reads-nudge.py` (new swallow blocks in the loaders must not add findings outside `ACCEPTED_RESIDUE`, `tests/test_silent_failure_lint.py:41-52`); `python3 scripts/gen-docs.py --check`; `python3 -m pytest tests/ -q` ONCE at the end of the whole batch (not per step). Record results in the handoff.
- **Done when:** every command exits 0. (~20 min)

## Testing Strategy
- Depth: Tier 3 (+0): behavioral tests that run the real hook as a subprocess; every behavior change has a red-before / green-after test; gap rows have a mutant that the test must kill; no snapshot or structural-only tests.
- Race tests are of two kinds: a deterministic held-lock test (hook must wait out the 2 s timeout and skip, and must FAIL against a copy without atomic_io) and a parallel test (>= 16 processes, ONE trial with `CK_STATE_LOCK_TIMEOUT=30`, `@pytest.mark.serial`, deterministic post-fix; red before is probabilistic, with the observed 7/8, 9/12, 11/12 loss rates). The statistical ones are labeled in their docstrings; a flaky green-before is not accepted as evidence, the deterministic test is.
- Every new test sets `ECC_HOOK_PROFILE` via `hook_env`; the existing helpers are not edited.
- Unverified inputs: failed-Read `tool_response` shape (Step 0); audit numbers in `A/tools/cpu_scale.py`, `A/tools/mb_probe.py`, `rd_probe.py` (owner checkout, not re-read).

## Validation commands
See Step 11. Per-step commands are in each step.

## Rollback Plan
One commit per step (conventional commits, one concern each): `fix(read-dedupe): ...`, `fix(loop-detect): ...`, etc. Rollback = `git revert <sha>` per commit, or `/rollback` to the `ck-checkpoint/<epoch>` tag taken before the first edit. No data migration: state files are per-session scratch and the unlocked fallback reads the same format. Do NOT use `git stash`.

## Risk Assessment
- **Low:** A-F8 (one comparison), A-F20 (one guard, only under-fires), MB2-4 (tests only).
- **Medium:** locking in three hooks (A-F10/F18/F25). Failure modes handled: atomic_io missing -> fallback; lock timeout (2 s of a 5 s budget) -> silent skip, one lost update; read-only state dir -> hint still emitted; foreign-owned `state.json` in memory-budget is ignored inside `fn` exactly like `load_state` (guards the `_mine` check; MB6 itself stays untested). memory-budget has no `timeout` in settings (`settings.json:301`, `:395`): UNVERIFIED what the platform default is; the 2 s lock wait is the worst-case added latency either way. Step 6 also moves the memory-budget write to `atomic_write_text`, which adds a file fsync and a directory fsync to every Stop (typically a few ms on APFS, more on a slow or network disk); accepted for the atomicity, and measured once by the implementer (`time` of 5 Stop runs before/after, numbers in the commit body).
- **Medium:** A-F9b depends on an unverified payload shape and possibly a non-firing event (Step 0).
- **Medium:** `memory-budget.py` is already listed in the silent-failure residue; `read-dedupe`, `loop-detect`, `batch-reads-nudge` are not. A new `except Exception` in a loader might add a scanner finding: validate in Step 11 and, if flagged, narrow the except to `(OSError, ImportError, SyntaxError, AttributeError)`.
- **Prior art:** MEASURED in Phase 0 (line 17): `review-record.py rejections search` hits are word-level only, none about these hooks.
- **GOD-NODE check:** `project-graph.py` not run (no Bash): UNVERIFIED. The four hooks are leaf scripts invoked from settings.json; the only reverse dependents expected are the tests above and `tests/test_advisory_hook_timeouts.py` / `tests/test_apply_advisory_timeouts.py` / `tests/test_stale_docs.py` (they mention the hook names): run them in Step 11.
- **Behavior changes visible to users:** `CK_NO_READ_DEDUPE=true` stops silencing; `CK_MEMORY_WARN_PCT` 0/negative/over 100 changes meaning (owner confirm on reject-vs-clamp); `--probe --memory-dir` bare exits 2 instead of 0.

## Code Quality
- `read-dedupe.py`, `loop-detect.py`, `memory-budget.py`: each keeps one job (advisory state); each gains one 10-12 line `_locked_update()` loader. The loader is copied three times on purpose: the hooks must stay copyable to a user-level hooks dir with no sibling imports (`memory-budget.py:6`); a shared module would break that. New tests share ONE helper (`tests/audit_state_helpers.py`), so the repeated setup is not copied (G-040).
- New cases are added by: a row in the parametrized mutant tables of the new tests; no if/elif edits.
- Limits: no new function over 50 lines, complexity <= 10, <= 5 parameters (`save_state(session, lines, size, only_if_grew=False)` is 4), nesting <= 4. `memory-budget.py` stays well under 300 lines; each new test file stays under 200 lines (Step 8 gives the split rule).
- Over-limit functions touched: none (`main` of memory-budget is 22 lines, `hook` 17).
