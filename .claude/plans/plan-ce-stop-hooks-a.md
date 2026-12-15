# Implementation Plan: CE stop-hooks batch 3 part A (gates)

## Status / next step
- **Status:** in review (draft 1, 2026-12-15)
- **Next step:** Step 1 - plan lines 66-83
- **Step map:** Step 1 (A-F1/F27) -> 66-83; Step 2 (A-F3 regex, both files) -> 84-104; Step 3 (A-F3 configured test_cmd) -> 105-113; Step 4 (A-F2) -> 114-122; Step 5 (A-F4) -> 123-131; Step 6 (A-F5) -> 132-140; Step 7 (A-D2/D3/D11 gaps) -> 141-153; Step 8 (brief gate F15/F16/BC3/BC5) -> 154-168; Step 9 (A-F14 latency) -> 169-182; Step 10 (E-F1 session-model) -> 183-195; Step 11 (changelog) -> 196-200; Step 12 (validation) -> 201-204. Line numbers are +/-2 after the Status block grew.
- **Open owner decisions:** none blocking. Items to confirm after landing are in "Owner items" below.
- **Progress lives in the handoff** (Tier 3: this block is written once; never edit after APPROVED).

Tier: 3

Files: `.claude/hooks/dod-stop-gate.py`, `.claude/hooks/delegation-report.py`, `.claude/hooks/brief-contract-gate.py`, `.claude/hooks/session-model.py`, `tests/hook_latency_probe.py`, `tests/test_hook_latency.py`, `tests/test_dod_stop_gate_runner.py`, `tests/test_dod_stop_gate_edits.py`, `tests/test_dod_stop_gate_config.py`, `tests/test_brief_contract_gate_audit.py`, `tests/test_session_model_quoted.py`, `changelog.d/fix-ce-stop-hooks.md`, `.claude/hooks/dod_cmd.py`, `tests/_dod_stop_fixtures.py`, `tests/test_hook_inventory.py`, `tests/test_dod_stop_gate_mutants_audit.py`

Count: 16 = 5 hook files (4 hooks + `dod_cmd.py`) + 2 latency files (modified) + 8 test files (incl. `_dod_stop_fixtures.py`, `test_hook_inventory.py`) + 1 changelog fragment.

## Agreed rules checked

MEASURED 2026-12-15 by the main session from this worktree: `ck decide match --path <f>` for every source file on `Files:` (dod-stop-gate.py, delegation-report.py, brief-contract-gate.py, session-model.py) printed nothing, rc 0, so no project or global rule is path-scoped to them. `ck decide match --text` probes ("Stop hook definition of done test command config", "parallel tests lock timeout memory budget", "full suite on the Pro one at a time") return only G-034 (games tests: n/a, not games) and G-036 (independent work in parallel; full suites one at a time per G-035): both are run-process rules and this plan follows them (targeted tests per step, one full suite per branch run by the parent). G-040 applies (300-line source / 200-line test caps, no module-level mutable state, one helper for repeated checks) and is handled in the steps. G-041, G-042, G-019: not touched. No active rule is contradicted.

Phase 0 searches (MEASURED, same day): `review-record.py rejections search "dod stop gate"` -> 12 word-level matches, none about dod-stop-gate; the closest prior is `iron-law-enforcement-hook` (CONDITIONAL 86: its command allowlist missed write flags such as `ruff --add-noqa` and `pytest --debug=`), the same failure shape as Step 3's wrapper list, so Step 3 tests wrappers and flags explicitly. `knowledge-ledger.py search "dod stop gate"` -> no match.

## Overview
Closes the Stop-hook audit rows for the three gate hooks and the model/latency probes:
dod-stop-gate (A-F1/F27, A-F2, A-F3/F4, A-F5, plus mutation gaps A-D2/D3/D11), delegation-report
(TEST_RUN kept identical to the gate's), brief-contract-gate (A-F15, A-F16, B-BC5, B-BC3),
session-model (E-F1) and the latency probe (A-F14). Part B (state hooks) is a separate plan.
Phase 0 design precheck: the model is "a gate reads the transcript JSONL (tool_use / tool_result
blocks) and the Bash command text, and decides from them"; the value sits in the classifier functions
of the four hook files and in the regexes shared by dod-stop-gate and delegation-report. Those
files are exactly the ones in `Files:`; nothing else in the repo carries the logic (settings.json
and `dispatch-registry.json` are untouched: all rows are fixable inside the hook files).
The two regexes live in two standalone hook files (hooks cannot import each other); the existing
parity test `tests/test_dod_stop_gate.py:126-128` (`test_c9_test_run_pattern_matches_delegation_report`)
pins `.pattern` equality, so the regex edit is applied byte-identically to both files.

Owner decisions (2026-12-15) applied here: hook behaviour changes A-F1/F27, A-F2, A-F3/F4 are
APPLIED, including A-F3's configured `test_cmd`; A-F16 only under `ECC_HOOK_PROFILE=strict`
(default profile unchanged); no bare `git stash` anywhere; new tests set `ECC_HOOK_PROFILE`
themselves; `mutant_hook` anchors must stay unique (`src.count(old) == 1`).

## Scope
- **In scope:** the rows above, one commit per concern, regression tests with red->green commands,
  mutants for the gaps, one changelog fragment.
- **Out of scope:** A-F13 (needs a `settings.json` edit: owner item, not ours); part B hooks
  (read-dedupe, loop-detect, memory-budget, batch-reads-nudge); applying `LINT_RUN` segment-matching
  (only tests get the stricter receipt; see Risk); editing `tests/_dod_stop_fixtures.py` beyond the one-line `mutant_hook` copy of `dod_cmd.py` (Step 1),
  `tests/test_dod_stop_gate*.py` (existing), `tests/test_brief_contract_gate.py`,
  `tests/test_session_model_argv.py` (all stay as they are and must stay green).

## Prerequisites
- Worktree `/Users/omarmokhtar/IdeaProjects/claudekit-ce-stop-hooks`; plan approved and recorded (plan-gate).
- Red-check method for every step (no bare `git stash`): write the test file FIRST and run it
  against the unmodified hook (that is the red run, kept in the commit message); then edit the hook
  and rerun (green). If a red re-check is needed later: `git diff -- <hook> > $SCRATCH/x.patch;
  git apply -R $SCRATCH/x.patch; <test>; git apply $SCRATCH/x.patch`, or copy the file aside.
- `$SCRATCH` = the session scratchpad directory, never `/tmp`.
- Existing anchors that must stay unique in `dod-stop-gate.py` (pinned by
  `tests/test_dod_stop_gate_mutants.py:39-54`): `if payload.get("stop_hook_active") or payload.get("stopHookActive"):`,
  `if env.get("ECC_HOOK_PROFILE") == "minimal":`, `after = [r for r in receipts if r[0] > last_edit]`,
  `if block.get("is_error") is True:`, `if re.match(r"Exit code [1-9][0-9]*", text):`,
  `if context_hot(path):`, `if not after or latest_failed or test_failed:`,
  `test_failed = bool(tests) and tests[-1][1] in failed` (x1 each as used), `return "test"` (exactly ONCE in the file), `TAIL_BYTES = 8 * 1024 * 1024`.
  Do not introduce a second `return "test"` or a second copy of any of these strings.

## Implementation Steps

### Step 1: A-F1 + A-F27 - credit a test run only when a segment's command word is the runner
- **File:** `tests/test_dod_stop_gate_runner.py` (Create, FIRST), then `.claude/hooks/dod-stop-gate.py` (Modify)
- **Cite (re-checked in the worktree):** `dod-stop-gate.py:35-41` TEST_RUN; `:93` `if TEST_RUN.search(command):` / `:94` `return "test"` inside `_receipt_kind` (`:85-98`).
- **Root cause:** `TEST_RUN.search(command)` matches the runner WORD anywhere in the command line, so `pip install pytest`, `grep pytest x`, `echo pytest`, `git commit -m 'ran pytest'` are credited as test runs (A-F1). A run piped into another command (`pytest | tail`) reports the exit status of `tail`, so a visibly failed run ("3 failed") reaches the transcript as a passing receipt (A-F27).
- **Fix (dod-stop-gate.py only; the `TEST_RUN` regex stays as is in this step, Step 2 extends it):** add pure helpers in a NEW sibling module `.claude/hooks/dod_cmd.py` (each <=50 lines, complexity <=10), so `dod-stop-gate.py` stays near its 207 lines instead of growing to ~290 (G-040 300-line cap). Import: `dod-stop-gate.py` adds `sys.path.insert(0, str(Path(__file__).resolve().parent))` then `import dod_cmd` (the same sibling-import style as `git_state.py` / `git_state_args.py`; the explicit insert covers `tests/_dod_stop_fixtures.py:load_hook`, which loads the hook by path with importlib, where the script dir is not on `sys.path`). `TEST_RUN` and `LINT_RUN` stay in `dod-stop-gate.py` (mutant anchors, `tests/test_dod_stop_gate_mutants.py:39-54`, and Step 7's D11 anchor); `dod_cmd._runs_tests(command, test_run, test_cmds=())` takes the regex as an argument, and `_receipt_kind` stays in the hook with its single `return "test"`. Copies: `tests/_dod_stop_fixtures.py:mutant_hook` (:84-93) copies only `context-budget-gate.py` beside the mutated hook, so add one line `shutil.copy(HOOKS / "dod_cmd.py", directory)` there (without it every existing mutant test fails on the import); Step 3's test helper copies it too. Add `"dod_cmd.py"` to the `HELPER` set in `tests/test_hook_inventory.py:25-28` with the comment `# imported by dod-stop-gate.py`; `gen-docs.py:_is_helper_module` (:91) detects the `import dod_cmd` line by itself, so the published hook count does not change (check with `python3 scripts/gen-docs.py --check`). Helpers:
  - `_blank_quotes(cmd)`: `re.sub(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"", '""', cmd)` so quoted text cannot match; also neutralise redirects first with `re.sub(r"\d*[<>]&\d*-?|&>>?", " ", cmd)` so `2>&1` is not read as a `&` separator.
  - `_segments(cmd)`: `re.split(r"(\|\||&&|\|&|;|\n|\||&)", blanked)`; return a list of `(segment_text, next_separator_or_"")`.
  - `_command_word_rest(segment)`: strip leading `(`, `{`, `!`, env assignments (`^\w+=\S*\s+`, repeated) and wrappers `sudo|time|nohup|exec|command|env|nice|caffeinate|npx|bunx|uv run|poetry run|pipenv run`, `timeout\s+\S+`, `arch\s+-\S+`, and the shell keywords `if|then|else|elif|while|until|do` (repeated), return the rest.
  - `_runs_tests(command, test_cmds=())`: True if any segment, whose next separator is not `|` or `|&` (unless `pipefail` occurs in the command), satisfies `TEST_RUN.match(rest)` (or, Step 3, a configured test command). `_receipt_kind` changes line `:93` to `if _runs_tests(command):` and keeps `return "test"` as the single occurrence. `LINT_RUN.search` (line `:95`) is NOT changed (see Out of scope).
- **Behaviour change to state in the commit body (owner-approved):** a piped run is no longer a receipt, so rule 2 can no longer see a visibly-failed piped run; `pytest -q | tail` now blocks once at Stop (the existing `stop_hook_active` retry still allows it). Residuals: `bash -c "pytest"` (quote-blanked) is not credited; an unquoted heredoc line starting with `pytest` is credited; `pytest || true` still credited.
- **Test (new file `tests/test_dod_stop_gate_runner.py`, <=200 lines; transcripts built with `_dod_stop_fixtures.edit/bash/result/write_transcript`, hook run with `run_hook(..., profile="standard")` which sets `ECC_HOOK_PROFILE` itself):**
  - parametrized "not a test run -> rc 2": `pip install pytest`, `grep -rn pytest .`, `echo pytest`, `git commit -m 'ran pytest'`, `pytest | tail -5`, `pytest -q 2>&1 | tee out.txt` (names e.g. `test_pip_install_pytest_was_credited_as_a_test_run`);
  - parametrized "is a test run -> rc 0": `pytest`, `python3 -m pytest tests/ -q`, `cd sub && pytest`, `FOO=1 pytest -x`, `sudo -E pytest`, `uv run pytest`, `(pytest)`, `pytest tests/ -q 2>&1`, and `set -o pipefail; pytest | tail`;
  - ordering still wins: composite `pytest && ruff check .` failed is still a failed TEST receipt (existing `test_c23` stays green).
  - Each case: transcript `[edit(), bash(cmd, "b1"), result("b1")]`; `run_hook({"transcript_path": ...})`.
- **Red:** `ECC_HOOK_PROFILE=standard python3 -m pytest tests/test_dod_stop_gate_runner.py -q` against the unmodified hook: the "not a test run" cases return rc 0 (red). **Green:** same command after the hook edit: all pass; also `python3 -m pytest tests/test_dod_stop_gate.py tests/test_dod_stop_gate_mutants.py -q` stays green.
- **Done when:** both commands pass; `grep -c 'return "test"' .claude/hooks/dod-stop-gate.py` prints 1. (~45 min)

### Step 2: A-F3 (part 1) - extend the runner regex in BOTH files identically
- **File:** `.claude/hooks/dod-stop-gate.py` (Modify `TEST_RUN`, `:35-41`), `.claude/hooks/delegation-report.py` (Modify `TEST_RUN`, `:42-47`); cases appended to `tests/test_dod_stop_gate_runner.py`
- **Cite:** dod `:35-41`, delegation-report `:42-47`, parity test `tests/test_dod_stop_gate.py:126-128`; delegation-report uses it at `:63` (`TEST_RUN.search(command)` in `classify`).
- **Root cause:** `make test`, `bundle exec rspec`, `rspec`, `phpunit`, `dotnet test`, `deno test`, `ctest`, `npm t` are real test commands that no receipt recognises, so a verified session still blocks (A-F3).
- **Fix:** make the pattern text byte-identical in the two files:
  ```
  TEST_RUN = re.compile(
      r"(^|[\s;&|(])("
      r"pytest|python3?\s+-m\s+pytest|tox|nox|jest|vitest|mocha|"
      r"(npm|pnpm|yarn|bun)\s+(run\s+)?t(est)?|go\s+test|cargo\s+test|"
      r"\S*gradlew\S*\s+(\S+\s+)*\S*test\S*|mvn\s+(\S+\s+)*test|"
      r"swift\s+test|xcodebuild\s+(\S+\s+)*test|"
      r"make\s+(test|tests|check)|(bundle\s+exec\s+)?rspec|phpunit|dotnet\s+test|"
      r"deno\s+test|ctest"
      r")\b")
  ```
  (the line-length cap of 100 is respected; note `t(est)?\b` keeps `npm tsc` out). delegation-report keeps `TEST_RUN.search` (its `classify` is an advisory report; segment matching is not required there, only the pinned pattern).
- **Test (append to `test_dod_stop_gate_runner.py`):** parametrized rc 0 for `make test`, `make check`, `bundle exec rspec`, `rspec spec/`, `phpunit`, `dotnet test`, `deno test`, `ctest`, `npm t`, `pnpm run t`; rc 2 for `make build`, `npm tsc`, `echo make test`. Plus parity via `_dod_stop_fixtures.load_hook()`: `classify("Bash", {"command": "make test"}) == "test"` from `load_hook(HOOKS / "delegation-report.py")` and `load_hook().TEST_RUN.pattern == load_hook(HOOKS / "delegation-report.py").TEST_RUN.pattern`.
- **Red/green:** `ECC_HOOK_PROFILE=standard python3 -m pytest tests/test_dod_stop_gate_runner.py -q` (new rc-0 cases red: pre-fix rc 2). Also `python3 -m pytest tests/test_dod_stop_gate.py -q -k c9` and `tests/test_delegation_report*.py` if present (`python3 -m pytest tests -q -k delegation`).
- **Done when:** green, and `tests/test_dod_stop_gate.py::test_c9_test_run_pattern_matches_delegation_report` passes. (~25 min)

### Step 3: A-F3 (part 2) - configured `test_cmd` is a test receipt
- **File:** `tests/test_dod_stop_gate_config.py` (Create, FIRST), `.claude/hooks/dod-stop-gate.py` (Modify)
- **Cite:** `config.json:47-52` `"project": {... "test_cmd": "python3 -m pytest tests/ -q" ...}` (only `project.test_cmd` exists; there is no `stack` key); the shell hooks read it the same way at `post-implement.sh:23-34` (`$SCRIPT_DIR/config.json`, refuse a symlink, `c.get('project',{}).get(key,'')`).
- **Root cause:** a project whose test command is `./scripts/verify.sh --fast {files}` or `just ci` has no receipt the regex can know; the gate blocks every such session.
- **Fix (owner-approved, not deferred):** `_configured_test_cmds(config_dir=None)` reads `Path(__file__).resolve().parent / "config.json"` (same file the shell hooks read): refuse a symlink (return `()`), `json.load`, take `project.test_cmd` if it is a non-empty `str`, cut the text at `{files}`, `_blank_quotes`, whitespace-normalise, drop values shorter than 8 chars and values whose first word is a shell no-op or printer (`echo`, `printf`, `true`, `:`, `exit`, `cat`, `test`, `[`), so a config of `echo` or `true` can never be a receipt; ANY exception -> `()` (fail open: the gate must not trap on a bad config). `decide` keeps its 5 parameters (dod-stop-gate.py:140): it calls `_configured_test_cmds()` once itself and passes the tuple to `_scan(lines, clock, start, test_cmds=())` and on to `_receipt_kind(name, tool_input, test_cmds=())` (keyword-with-default, 4 and 3 parameters, so existing callers and tests keep working). Existing unit tests that call `decide` directly read the repo's own `config.json` (`python3 -m pytest tests/ -q`), which the runner regex already credits, so their verdicts do not change. Trust boundary: `Edit`/`Write` of `.claude/hooks/config.json` is denied outright by plan-gate in adopted repos (`plan-lib.sh:57-60`) and is Tier 3 (approved plan needed) in the kit; a shell write is not covered by that gate, so the file is as trusted as the hook files themselves, no more. The no-op first-word filter and 8-char minimum stop the cheap forgery (`test_cmd: "echo"`). In `_runs_tests` a segment also counts when its normalised `rest` equals a configured command or starts with it followed by a space. Config values are only COMPARED, never executed.
- **Test (new file, <=200 lines):** helper copies `dod-stop-gate.py`, `dod_cmd.py` and `context-budget-gate.py` plus a written `config.json` into `tmp_path/hooks` and runs `run_hook(payload, hook_path=copy)`. Cases: config `{"project": {"test_cmd": "./scripts/verify.sh --fast {files}"}}` and transcript `[edit(), bash("./scripts/verify.sh --fast a.py"), result("b1")]` -> rc 0; same transcript with NO config -> rc 2 (red pre-fix); `cd sub && ./scripts/verify.sh --fast a.py` -> 0; `./scripts/verify.sh | tail` -> 2 (piped); config `test_cmd: "just ci"` + `echo just ci` -> 2; config.json as a symlink to a real file -> ignored (rc 2); malformed JSON / `test_cmd` not a string / empty -> no crash, rc 2 (not a trap, not rc 1).
- **Red/green:** `ECC_HOOK_PROFILE=standard python3 -m pytest tests/test_dod_stop_gate_config.py -q`; red on the unmodified hook (first case rc 2), green after.
- **Done when:** green; `python3 -m pytest tests/test_dod_stop_gate.py tests/test_dod_stop_gate_mutants.py tests/test_dod_stop_gate_runner.py -q` stays green. (~40 min)

### Step 4: A-F2 - a failed or denied edit is not an edit
- **File:** `tests/test_dod_stop_gate_edits.py` (Create, FIRST; later steps append), `.claude/hooks/dod-stop-gate.py` (Modify)
- **Cite:** `_scan` `:107-137`: edits appended as `(seq, path)` at `:130`, no id (`ident` is read at `:124`); failed ids are collected at `:135-136`; `decide` uses `edits[-1][0]`, `edits[-1][1]`, `{p for _, p in edits}` at `:158` and `:172-173`.
- **Root cause:** an Edit/Write whose `tool_result` is an error (denied by a hook or the user, or a failed patch) still counts as an edit, so Stop blocks after a refused edit.
- **Fix:** append `(seq, path, ident)`; in `decide` right after `edits, receipts, failed = scanned` drop `[e for e in edits if e[2] is None or e[2] not in failed]` and `return 0, ""` if none remain; update the three tuple uses (`edits[-1][0]` keeps working; `files = len({e[1] for e in edits})`). Keep `last_edit = edits[-1][0]` and the M3 anchor line untouched.
- **Test:** `[edit(tool_id="e1"), result("e1", "denied", is_error=True)]` -> rc 0 (red pre-fix: rc 2); control: `[edit("a.py","e0"), edit("b.py","e1"), result("e1","denied",True)]` still rc 2 (e0 counts, message names `a.py`); control: successful edit result `result("e1","ok")` still rc 2.
- **Red/green:** `ECC_HOOK_PROFILE=standard python3 -m pytest tests/test_dod_stop_gate_edits.py -q -k failed_edit`.
- **Done when:** green plus existing dod tests green. (~25 min)

### Step 5: A-F4 - extension check case-insensitive, more code suffixes
- **File:** `tests/test_dod_stop_gate_edits.py` (Modify), `.claude/hooks/dod-stop-gate.py` (Modify)
- **Cite:** `CODE_EXT` `:31-32`; `_edit_path` `:74-82`, check at `:78` (`path.endswith(CODE_EXT)`).
- **Root cause:** suffix matching is case-sensitive (`A.PY`, `Main.JAVA` never gate) and the list misses `.php .kts .vue .svelte .dart .lua .scala .ex`.
- **Fix:** `:78` -> `path.lower().endswith(CODE_EXT)`; append `".php", ".kts", ".vue", ".svelte", ".dart", ".lua", ".scala", ".ex"` to `CODE_EXT` (still within the 100-char wrap). `IGNORED_PARTS` compares the original path, unchanged.
- **Test:** parametrized edit of `src/A.PY`, `app.vue`, `x.php`, `lib/a.ex`, `Main.KTS`, `w.svelte`, `m.dart`, `a.lua`, `S.scala` with no receipt -> rc 2 (red pre-fix: rc 0); `notes.md` and `.claude/plans/x.py` stay rc 0 (control).
- **Red/green:** `ECC_HOOK_PROFILE=standard python3 -m pytest tests/test_dod_stop_gate_edits.py -q -k suffix`.
- **Done when:** green. (~15 min)

### Step 6: A-F5 - a pathological JSON line must not fail the whole gate open
- **File:** `tests/test_dod_stop_gate_edits.py` (Modify), `.claude/hooks/dod-stop-gate.py` (Modify)
- **Cite:** `_scan` `:119-122`: `except ValueError:` at `:121`; the `main()` catch-all `:202-203` returns 0.
- **Root cause:** `json.loads` on a 100k-deep nested line raises `RecursionError` (not a `ValueError`); it escapes `_scan`, `decide`'s `except Exception` (`:153-154`) swallows it and returns 0 for the whole transcript, so ONE hostile/garbled line disables the gate.
- **Fix:** `except (ValueError, RecursionError):` at `:121`.
- **Test:** transcript `[edit(), "[" * 100000 + "]" * 100000]` -> rc 2 (red pre-fix: rc 0). Mutant: via `mutant_hook(tmp_path / "m", "except (ValueError, RecursionError):", "except ValueError:")` (the post-fix anchor, unique) and assert the same transcript gives rc 0 on the mutant, rc 2 on the hook. Anchor uniqueness is asserted by `mutant_hook` itself.
- **Red/green:** `ECC_HOOK_PROFILE=standard python3 -m pytest tests/test_dod_stop_gate_edits.py -q -k recursion`.
- **Done when:** green. (~15 min)

### Step 7: A-D2 / A-D3 / A-D11 - mutation gaps in the gate
- **File:** `tests/test_dod_stop_gate_edits.py` (Modify, Steps 4-6) and `tests/test_dod_stop_gate_mutants_audit.py` (Create, this step's mutant table), so each stays <=200 lines
- **Cite (current):** `AGENT_TOOLS = ("Agent", "Task")` `:29`; `VERIFIER_AGENTS = ("verifier", "reviewer", "code-reviewer")` `:30`; `LINT_RUN` `:42` ends `|tsc|eslint)\b")`. The audit text says "findings file lists them": yes, the findings file lists D2, D3, D11.
- **Root cause:** nothing pins these three constants; dropping `Task`, `code-reviewer` or `eslint` stays green (A-D2/D3/D11).
- **Fix:** none in source (test-only gap closure).
- **Test + mutant (one table `MUTANTS = {id: (old, new, lines, rc_real, rc_mutant)}`, run via `mutant_hook(tmp_path / "m", old, new)` then `run_hook(..., hook_path=mutant)`; `mutant_hook` asserts `src.count(old) == 1`):**
  - D2: old `AGENT_TOOLS = ("Agent", "Task")` -> `AGENT_TOOLS = ("Agent",)`; lines `[edit(), use("a1", "Task", subagent_type="verifier"), result("a1")]`; real rc 0, mutant rc 2.
  - D3: old `VERIFIER_AGENTS = ("verifier", "reviewer", "code-reviewer")` -> `VERIFIER_AGENTS = ("verifier", "reviewer")`; lines `[edit(), use("a1", "Agent", subagent_type="code-reviewer"), result("a1")]`; real 0, mutant 2.
  - D11: old `|tsc|eslint)` -> `|tsc)`; lines `[edit(), bash("eslint .", "b1"), result("b1")]`; real 0, mutant 2.
  Because the hook runs unmodified for the "real" side, these are green before and after (they are pure gap tests): the proof they bite is that the mutant verdict differs.
- **Red/green:** `ECC_HOOK_PROFILE=standard python3 -m pytest tests/test_dod_stop_gate_mutants_audit.py tests/test_dod_stop_gate_edits.py -q -k mutant`. Mutants killed: D2, D3, D11 (and F5 from Step 6).
- **Done when:** green. (~20 min)

### Step 8: brief-contract-gate - A-F15, A-F16, B-BC5, B-BC3
- **File:** `tests/test_brief_contract_gate_audit.py` (Create, FIRST), `.claude/hooks/brief-contract-gate.py` (Modify)
- **Cite:** `CAP_RE` `:26` (`...|scratchpad"` no word boundary); `GATED = {"Agent", "Task"}` `:28`; heading match `:43-44` (`re.search(r"(?m)^" + re.escape(h) + r"\s*$", prompt)`); cap check `:45`. Strict-only gate at `main()` `:54-55`. Existing test helpers `tests/test_brief_contract_gate.py:17-32` (`GOOD`, `_run`, `_agent`) are NOT imported (module-level private helpers); the new file defines its own thin `_run(payload, profile)` that sets `ECC_HOOK_PROFILE` in the child env explicitly.
- **Root cause (F15):** `scratchpad` has no word boundary, so `scratchpadding` satisfies the "return size" contract. **(F16):** headings that appear only inside a fenced code block (an example, a quoted template) count as the brief's own headings.
- **Fix:** (a) `CAP_RE = re.compile(r"(?i)\bat most \d+ words\b|\bscratchpad\b")`; (b) add `FENCE_RE = re.compile(r"(?ms)^[ \t]{0,3}(`{3,}|~{3,})[^\n]*\n.*?^[ \t]{0,3}\1[`~]*[ \t]*$")` and match headings against `body = FENCE_RE.sub("", prompt)` (closed fences only; an unclosed fence is left as is). The cap line check still uses the whole prompt (a fenced example cap line is the same class but is not in the audit row; recorded as residual). Strict profile only: unchanged `main()`; the default profile still exits 0 without reading the prompt.
- **Behaviour change to flag (owner confirmed strict-only):** a brief that wraps ALL its headings in one fence is now rejected under `strict`. `tests/test_brief_contract_gate.py::test_kit_command_briefs_pass_strict_gate` (`:54-57`) feeds the extracted fence CONTENT, not the fence, so it stays green; the implementer runs it after the edit.
- **Test (`tests/test_brief_contract_gate_audit.py`, <=200 lines):**
  - F15: GOOD brief with its cap line replaced by `scratchpadding is fun` -> rc 2 strict (red pre-fix: rc 0), stderr names the return-size line; `scratchpad` as a whole word (`Longer output goes to a scratchpad file.`) -> rc 0.
  - F16: a prompt whose four headings appear only inside a ```` ``` ```` block (plus a cap line outside) -> rc 2 strict (red pre-fix: rc 0); same prompt with `~~~` fences -> rc 2; a brief with real headings AND an unrelated fenced code block -> rc 0 (no over-stripping); same fenced-only prompt under `profile="standard"` -> rc 0 (default unchanged, pins the owner decision); unclosed fence -> unchanged behaviour (documented).
  - B-BC5 (mutant): old `GATED = {"Agent", "Task"}` -> `GATED = {"Agent"}`; payload `_agent("no headings", tool="Task")` -> rc 2 on the real hook, rc 0 on the mutant. Kills: drop of `Task` from GATED.
  - B-BC3 (mutant): old (post-fix) `|\bscratchpad\b")` -> `")`; GOOD brief with cap line `Longer output goes to a scratchpad file.` -> rc 0 real, rc 2 mutant. Kills: dropping the scratchpad alternative.
  - Mutant helper: local `_mutant(tmp_path, old, new)` copies the hook to `tmp_path`, asserts `src.count(old) == 1`, writes the replaced copy.
- **Red/green:** `python3 -m pytest tests/test_brief_contract_gate_audit.py -q` (red on the F15/F16 cases pre-fix; BC5/BC3 are gap tests); then `python3 -m pytest tests/test_brief_contract_gate.py -q`.
- **Done when:** both commands pass. (~40 min)

### Step 9: A-F14 - latency probe times Bash and Edit, with a 3x ceiling
- **File:** `tests/test_hook_latency.py` (Modify tests FIRST), `tests/hook_latency_probe.py` (Modify)
- **Cite:** probe `noop_payload` `:21-24` (a `NoSuchTool` payload, so only the dispatcher is measured), `child_env` `:27-30`, `time_dispatch_once` `:33-45` (cwd `REPO_ROOT`, raises on nonzero exit), `DEFAULT_CEILING_MS = 1500.0` `:15`, `ceiling_ms` `:56-67`; existing tests `tests/test_hook_latency.py:31-67`.
- **Root cause:** #152's gate measures a payload no registry row matches, so per-tool PreToolUse cost (the real hooks) is never gated; the 1500 ms ceiling is ~5x the dispatcher baseline.
- **Fix:** (a) `payload_for(tool)` returns the existing noop payload for `"NoSuchTool"`, `{"command": "true"}` for `Bash`, and an Edit on `<tmp project>/notes.txt` (`old_string`/`new_string` small) for `Edit`; (b) `time_dispatch_once(hooks_dir=None, tool="NoSuchTool", project_dir=None)`: for Bash/Edit run with `CLAUDE_PROJECT_DIR` and cwd set to a fresh temp dir holding an empty `.claude/` and `notes.txt` (non-Tier-3, non-code file, no `.claude/plans`, so plan-gate/checkpoint-gate/dod-stop do not block and nothing is written into the repo); keep "nonzero exit raises"; (c) `median_dispatch_ms(runs, warmups, hooks_dir, tool="NoSuchTool")`; (d) ceilings: `TOOL_CEILING_MS = {"NoSuchTool": 1500.0, "Bash": ..., "Edit": ...}` where Bash/Edit = `CEILING_FACTOR (3) x idle baseline median` rounded up to the next 50 ms, `ceiling_ms(env=None, tool="NoSuchTool")` with the env override `CK_HOOK_LATENCY_CEILING_MS` still applying to all tools. The implementer MEASURES the two baselines on an idle machine (7 timed runs after 2 warm-ups, no other pytest running) and writes the numbers into the commit body; the audit numbers were taken at load ~400 and are "Suspected". NoSuchTool stays at 1500: tightening it is an owner item.
- **Test (appended to `tests/test_hook_latency.py`, stays <=200 lines):**
  - `test_bash_and_edit_probe_exit_zero` (parametrized `Bash`, `Edit`): `time_dispatch_once(tool=t) > 0` (red pre-fix: `TypeError`, unexpected kwarg).
  - `test_per_tool_slow_handler_is_measured` (`@pytest.mark.serial`): `_copied_hooks(tmp_path)`, write `hooks/slow-probe.sh` (`#!/usr/bin/env bash` / `sleep 0.3` / `exit 0`), add a row `{"id": "slow-probe", "file": "slow-probe.sh", "runner": "bash", "tier": "advisory", "matcher": "Bash"}` to the copied `dispatch-registry.json` `events.PreToolUse`; assert `median_dispatch_ms(runs=3, warmups=1, hooks_dir=hooks, tool="Bash") - median_dispatch_ms(runs=3, warmups=1, hooks_dir=hooks, tool="NoSuchTool") >= 200.0` (differential, not absolute: robust to machine speed). The old probe cannot time Bash at all, so this proves the new probe is sensitive to a per-tool handler.
  - `test_tool_dispatch_median_is_under_the_ceiling` (`serial`, parametrized `Bash`, `Edit`): `verdict(median_dispatch_ms(tool=t), ceiling_ms(tool=t)) is None`.
  - The ceilings are not left as `...`: the implementer measures `BASELINE_MS = {"Bash": <n>, "Edit": <n>}` (idle machine, 7 runs after 2 warm-ups) and pins those two numbers in the probe and the commit body; `TOOL_CEILING_MS` is DERIVED, `{t: _ceiling_from_baseline(b) for t, b in BASELINE_MS.items()}` with `_ceiling_from_baseline(ms) = 50 * ceil(CEILING_FACTOR * ms / 50)`, so no second constant can drift. `test_ceiling_rounds_three_times_up_to_50ms` checks the formula on behaviour: `_ceiling_from_baseline(300) == 900`, `(301) == 950`, `(0.4) == 50`. (Replaces a constant-vs-constant check that could not fail.)
- **UNVERIFIED (the implementer resolves before editing):** registry rows may carry extra invariants for new rows (`dispatch.sh:218` "REGISTRY INVARIANT"; the registry itself is read from `$SCRIPT_DIR/dispatch-registry.json`, `dispatch.sh:185`, so a copied hooks dir is self-contained); that the Bash/Edit payloads exit 0 through the real handlers in a temp project (if a handler exits 2 for the probe payload, change the probe payload, not the handler); the measured baselines.
- **Red/green:** `python3 -m pytest tests/test_hook_latency.py -q -p no:randomly` (serial-marked tests need an otherwise idle machine).
- **Done when:** green twice in a row on an idle machine (flakiness check). (~50 min)

### Step 10: E-F1 - macOS KERN_PROCARGS2 argv reader
- **File:** `tests/test_session_model_quoted.py` (Create, FIRST), `.claude/hooks/session-model.py` (Modify)
- **Cite:** `_args_from_proc` `:26-33` (Linux only), `_args_from_ps` `:36-42` (`.stdout.split()` at `:40`), `_from_argv` `:45-54` (`:48` `args = _args_from_proc(pid) or _args_from_ps(pid)`). Existing tests `tests/test_session_model_argv.py` (`:15,25,32,47`) stay unmodified and green; they monkeypatch `_args_from_proc`/`subprocess.run`, so the new source must sit between the two in the `or` chain without calling `ctypes` when `_args_from_proc` returns data.
- **Root cause:** on macOS `/proc` does not exist, so argv comes from `ps -ww -o args=` and is `.split()` on whitespace: a SINGLE argv element `"--model injected-x"` (a quoted prompt argument) is read as `--model` followed by `injected-x`, so a user-controlled argument decides the session model.
- **Fix:** add `_parse_procargs2(raw)` (pure): `argc = int.from_bytes(raw[:4], sys.byteorder)`; skip the NUL-terminated exec path, then the NUL padding, then take exactly `argc` NUL-separated strings (empty strings preserved, decode `utf-8` with `replace`); return `[]` on a short/malformed buffer. Add `_args_from_procargs2(pid)`: `sys.platform == "darwin"` only, `ctypes`/`ctypes.util.find_library("c")`, `mib = (c_int * 3)(1, 49, pid)` (CTL_KERN, KERN_PROCARGS2), size probe call with a NULL buffer then a second call into `create_string_buffer(size)`, return `_parse_procargs2(buf.raw[:size.value])`; every exception -> `[]` (same-uid processes only; a failure falls through to `ps`). New chain: `_args_from_proc(pid) or _args_from_procargs2(pid) or _args_from_ps(pid)`. The `ps` fallback keeps its whitespace split (residual, documented in the module docstring; it now only runs when sysctl is refused).
- **Test (`tests/test_session_model_quoted.py`, <=200 lines; loads the hook with `importlib` like `test_session_model_argv.py:8-12`):**
  - `test_parse_procargs2_synthetic_buffer`: build `argc.to_bytes(4, sys.byteorder) + b"/bin/claude\0\0\0" + b"claude\0--model\0opus\0" + b"HOME=/x\0"` -> `["claude", "--model", "opus"]`; a buffer with `argc=1` and element `--model injected-x` -> one element; malformed/short -> `[]` (red pre-fix: AttributeError, no parser; runs on every OS).
  - `test_procargs2_precedes_ps_and_proc_wins` (monkeypatch; no real sysctl): `_args_from_proc` -> `[]`, `_args_from_procargs2` -> `["claude","--model","m1"]`, `subprocess.run` raises: `_from_argv("123") == "m1"` and ps not called; with `_args_from_proc` -> `["x","--model","m0"]` the procargs2 reader is not called.
  - `test_quoted_model_text_is_not_a_flag` (`skipif sys.platform != "darwin"`, red only on macOS pre-fix): `subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)", "--model injected-x"])`, `_from_argv(proc.pid) is None`; `finally: proc.kill()`. On Linux `/proc` is already exact so this is green there both before and after (stated in the test docstring).
  - positive control (darwin and linux): sleeper started with separate args `"--model", "real-x"` -> `"real-x"`.
- **Red/green:** `python3 -m pytest tests/test_session_model_quoted.py tests/test_session_model_argv.py -q` (red: first test fails pre-fix everywhere, the darwin test fails pre-fix on macOS).
- **Done when:** green on this macOS machine; `ruff check .claude/hooks/session-model.py` clean (ctypes import inside the function keeps the Linux import cheap). (~45 min)

### Step 11: Changelog fragment
- **File:** `changelog.d/fix-ce-stop-hooks.md` (Create)
- **Description:** per `changelog.d/README.md:9-16`: first line `### Fixed` (or an existing `[Unreleased]` title), then `- ` bullets, no blank lines, continuation lines indented by two spaces. Bullets: dod-stop-gate credits a test run only as a segment's command word and no longer credits piped runs (`pytest | tail` now blocks once); accepts `make test`, `rspec`, `phpunit`, `dotnet test`, `deno test`, `ctest`, `npm t` and the configured `project.test_cmd`; a failed/denied edit no longer blocks; case-insensitive and wider code suffixes; a pathological JSON line no longer disables the gate; brief-contract-gate (strict only): `\bscratchpad\b` and fenced headings do not satisfy the contract; session-model reads argv through `KERN_PROCARGS2` on macOS; the latency gate times Bash and Edit dispatch with a 3x ceiling.
- **Done when:** `python3 scripts/build-changelog.py --check` passes. (~10 min)

### Step 12: Branch-top validation (no edit)
- Run, in this order: `python3 -m pytest tests/test_dod_stop_gate.py tests/test_dod_stop_gate_mutants.py tests/test_dod_stop_gate_runner.py tests/test_dod_stop_gate_edits.py tests/test_dod_stop_gate_config.py tests/test_brief_contract_gate.py tests/test_brief_contract_gate_audit.py tests/test_session_model_argv.py tests/test_session_model_quoted.py tests/test_hook_latency.py -q`; `ruff check src/ tests/ scripts/ .claude/operations/scripts/`; `mypy`; `python3 scripts/gen-docs.py --check`; `python3 scripts/gen-registry.py --check`; `python3 scripts/build-changelog.py --check`; `shellcheck install.sh .claude/hooks/*.sh`; then ONE full `python3 -m pytest tests/ -q` at the branch top (zero failures tolerated; reuse an already-finished run for the same base if one exists).
- **Done when:** all green; `wc -l` of each touched file <300 (src) / <200 (tests). (~30 min)

## Testing Strategy
- Depth: Tier 3 (+1 because the gates run on every Stop/Agent spawn): behavioural subprocess tests of each hook with `ECC_HOOK_PROFILE` set explicitly in the child env (`run_hook(profile=...)` for dod; own `_run` for the brief gate), red before the fix, green after; mutants only for pure gaps (D2, D3, D11, BC3, BC5) plus F5.
- Every behaviour change has a regression test; no test depends on the real `~/.claude`.
- The kit-brief regression `test_kit_command_briefs_pass_strict_gate` and the dod mutant table (`tests/test_dod_stop_gate_mutants.py`) are the guard rails for Steps 1-8.

## Validation commands
See Step 12; per step: the red/green command quoted in each step.

## Rollback Plan
One commit per step: `git revert <sha>` per concern, in reverse order. No settings.json, registry, or runtime state is touched, so a revert needs no migration. Task checkpoint: `/rollback` to the `ck-checkpoint/<epoch>` tag taken before the first edit.

## Risk Assessment
- **Medium (behaviour):** A-F27 means `pytest | tail`-style runs stop being receipts and block once at Stop; owner-approved. The block still happens only once (`stop_hook_active`).
- **Medium (strictness):** A-F16 rejects a brief whose headings live only in a fence (strict only).
- **Low:** F2/F4/F5/F3-config only add "allow" paths or widen what gates; config reading is fail-open and compare-only (never executes the value; symlink refused).
- **Residuals (documented, not fixed):** `bash -c "pytest"` not credited; `pytest || true` credited; `LINT_RUN` keeps substring matching (`git commit -m 'ran ruff check'` is credited as lint); `ps` fallback still whitespace-splits when sysctl is refused; cap line inside a fence still counts.
- **File size:** the helpers live in `dod_cmd.py`, so `dod-stop-gate.py` ends near 225 lines and `dod_cmd.py` near 90 (limit 300 each); `wc -l` both after Step 3.
- **Blast radius:** no GOD-NODE check was possible (`project-graph.py` not run, no Bash tool): UNVERIFIED. The two hooks are leaf scripts invoked by the dispatcher only; the shared surface is `TEST_RUN` pattern parity, pinned by an existing test.
- **UNVERIFIED:** Phase 0 prior searches and `ck decide match` (no Bash tool); `dispatch.sh` registry mechanics and Bash/Edit probe payloads exiting 0 (Step 9); the 3x baselines (to be measured); `RecursionError` on the project's minimum Python (py3.9..3.13 all raise it for 100k nesting; confirm on the CI interpreter).
- **Prior searches:** not run; no prior rejection or ledger hit is known. Treat a miss as unknown.

## Owner items (written up, not blocking)
- Tighten `NoSuchTool`'s 1500 ms ceiling (A-F14): left at 1500, per-tool ceilings are the new gate.
- A-F13: needs a `settings.json` edit: owner `!` command, not in this plan.
- Confirm A-F16's strict-only strictness after the first week of use.

## Code Quality
- `_blank_quotes`, `_segments`, `_command_word_rest`, `_runs_tests`, `_configured_test_cmds` (dod-stop-gate.py) - each single responsibility: one text transform or one decision.
- `_parse_procargs2` / `_args_from_procargs2` (session-model.py) - parser is pure and separate from the sysctl call.
- `payload_for`, `TOOL_CEILING_MS` (probe) - one per-tool table.
- New cases are added by: table rows (`MUTANTS`, parametrized lists, `TOOL_CEILING_MS`), not by if/elif edits.
- Limits: no new function exceeds 50 lines, complexity 10, 5 params, nesting 4 (`decide` stays at 5: the configured commands are read inside it, not passed in).
- Over-limit functions touched: `decide` (`dod-stop-gate.py:140-176`, 37 lines) gains ~4 lines and stays under 50.
