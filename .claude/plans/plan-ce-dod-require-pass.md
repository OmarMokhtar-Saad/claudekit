# Plan: ce-dod-require-pass - the DoD Stop gate requires the latest TEST run to have passed (owner decision 2026-12-14, Q1)

Status: ready for review (stacked on `ce/dod-stop` = PR #154, not merged; this branch cannot land before it)
Next step: Step 1 (write the red tests), then Step 2 (watch them fail), then Step 3 (hook change), Step 4 (mutants), Step 5 (docs). Nothing touches `.claude/settings.json`.
Tier: 2 (one hook, two test files, one README section, one changelog fragment; no `src/claudekit/security/` path, no schema). The hook can block session end, so the reviewer should read it as enforcement code.
Verdict: BUILD (the gate stays UNWIRED).

Files: .claude/hooks/dod-stop-gate.py, tests/test_dod_stop_gate.py, tests/test_dod_stop_gate_mutants.py, .claude/hooks/README.md, changelog.d/ce-dod-require-pass.md

(NOT touched: `tests/_dod_stop_fixtures.py` - existing builders `edit/bash/use/result` are enough; `tests/test_structure.py` - no new hook, the UNWIRED row at `tests/test_structure.py:238` stays; AGENTS.md / README.md / docs/HOOKS.md - no component count changes, so gen-docs output is unchanged; `.claude/settings.json`, `dispatch-registry.json`, `.claude/profiles/*`, `.ai/*`.)

## Agreed rules checked
`ck decide match "dod stop gate test receipt"` run by the main session 2026-12-14: no match (rc 0, empty). Prior searches run the same day: `review-record.py rejections search dod stop gate receipt` returned only unrelated briefs (session-start helper split, reflection ledger fixture, ruff/pytest write flags); `knowledge-ledger.py search dod stop receipt` returned 2 keyword-only matches (install receipt manifest, research cache citations), none about the DoD gate.
- **G-040** (clean code): APPLIES. Hook stays <=300 lines (190 now, about 200 after), each test file <=200 lines (88 and 95 now; about 125 and 110 after), no module-level mutable state, shared setup stays in `tests/_dod_stop_fixtures.py`, one scenario table drives the mutants (no copy-pasted blocks). Lint is in the validation block.
- **G-010** (no cap stops work on the costliest turn): APPLIES, preserved: the `context_hot` advisory downgrade (mutant M7, case C12) stays on the same path for every new block reason.
- **G-036** (independent work in parallel): execution note only; the steps are sequential because tests-first.
- G-041 (Allure), G-042 (HTML mock), G-034 (games): not applicable (no Java tests, no UI, not games).

## Phase 0: design precheck and evidence

Ownership/data model: unchanged from `plan-ce-dod-stop.md`. The hook is a pure function of the Stop payload plus the main-session transcript tail. Value sits entirely in `.claude/hooks/dod-stop-gate.py` (verdict lines 143-158, receipt classification 82-91, scan 100-125) and its two pin-test files. No state file, no event-log kind, no `src/` change.

Gap CONFIRMED on this worktree (read this run, so the Stop-and-ask condition does not fire):
- `.claude/hooks/dod-stop-gate.py:82-88` `_is_receipt` returns one boolean for Bash `TEST_RUN` OR `LINT_RUN` and for verifier subagents, so all three kinds are interchangeable.
- `:121-122` `_scan` appends `(seq, ident)` with no kind.
- `:147-149` the verdict looks only at `after[-1]` (the LATEST receipt of any kind): `latest_failed = bool(after) and after[-1][1] in failed`, then `if not after or latest_failed:` blocks.
- Concrete bypass: edit, `pytest` fails (`is_error` true), then a passing `ruff check .` or a `reviewer` Agent call. `after[-1]` is the lint/reviewer, not failed, so `decide` returns `(0, "")`. No existing test covers it: C2/C2b (`tests/test_dod_stop_gate.py:26-33`) end on the failed test, and C3 (`:36-42`) has only passing runs.

Prior searches: run by the main session 2026-12-14; results recorded under "Agreed rules checked" (no related hit).

## The rule (stated explicitly)

After the LAST code edit in the transcript tail (receipts are only those with a later sequence number, unchanged `:147`), classify each receipt as `test` (Bash matching `TEST_RUN`), `lint` (Bash matching `LINT_RUN`, only if not a test) or `verifier` (Agent/Task with a verifier/reviewer subagent). Then:

1. No receipt of any kind -> BLOCK, "no verification ran after the last edit" (unchanged).
2. The LATEST `test` receipt failed -> BLOCK, "the latest test run failed", REGARDLESS of any later lint or verifier receipt, passing or not (NEW; this is the owner decision).
3. The latest receipt of any kind failed (lint or verifier failing after a passing test, or a failing last receipt generally) -> BLOCK, "the last verification run failed" (unchanged; kept so this change only ADDS blocks and never loosens anything).
4. Otherwise ALLOW. This includes a session where NO test ran after the edit but lint and/or a verifier passed (unchanged).

Decisions inside the rule and why:
- **Lint-only / verifier-only still passes (rule 4).** Decided: keep. The owner's wording is "the latest test run after the last edit must have passed", which says nothing about a test having to exist. Many edited files have no test runner at all (`.sh`, `.gd`, hook scripts, notebooks), and demanding a test run would turn the gate from "fail-open on a missed check" into "force a test where none can run", the trap the fail-open design exists to avoid. It is flagged as Owner decision 1 with default NO (do not require a test run to exist).
- **Latest test, not any test.** A test that failed and was then re-run green (fix applied without a code-extension edit, flake, env fix) clears. The ALLOW case C19 and mutant M10 pin "latest".
- **A failed test BEFORE the last edit is irrelevant** (the edit invalidates it), same as ordering rule M3 today; case C21 pins it.
- **Composite commands.** A Bash command matching both patterns (`pytest && ruff check .`) is classified `test` (test checked first), because it ran the tests; a nonzero exit marks it failed as one unit.
- **Pending test (no `tool_result` yet) counts as not failed** (fail open), same as today's pending-receipt rule; case C22 pins it.
- Accepted heuristic limits, unchanged: `echo pytest` or `pytest | tail` (exit status of the pipe) can mislead; a subset run (`pytest -k x`) counts as a test run; edits made inside subagents are invisible.

## Implementation steps (tests first: red, then green)

### Step 1 - File: `tests/test_dod_stop_gate.py` (add cases, stays <=200 lines)
Add after C3 (`:36-42`), using the existing `_verdict` helper (`:16-18`) and builders (`bash(command, tool_id)`, `result(tool_id, text, is_error)`, `use(...)`). New cases (distinct tool ids per run):
- C17 RED: `[edit(), bash("pytest", "b1"), result("b1", "boom", True), bash("ruff check .", "b2"), result("b2")]` -> exit 2 and stderr contains `latest test run failed`. Fails today (exit 0): this is the bug.
- C18 RED: `[edit(), bash("pytest", "b1"), result("b1", "boom", True), use("a1", "Agent", subagent_type="reviewer"), result("a1")]` -> exit 2. Fails today.
- C19 ALLOW: `[edit(), bash("pytest", "b1"), result("b1", "boom", True), bash("pytest", "b2"), result("b2")]` -> exit 0 (a later passing test clears; "latest").
- C20 RED (regression pin, green before and after): `[edit(), bash("pytest", "b1"), result("b1"), bash("ruff check .", "b2"), result("b2", "boom", True)]` -> exit 2 (rule 3 kept).
- C21 ALLOW (pin): `[bash("pytest", "b1"), result("b1", "boom", True), edit(), bash("ruff check .", "b2"), result("b2")]` -> exit 0 (a failed test before the last edit is stale; lint-only fallback, rule 4). C3 (`:36-42`) already pins lint-only and verifier-only ALLOW; reference it in a comment, do not duplicate.
- C22 ALLOW (pin): `[edit(), bash("pytest", "b1"), bash("ruff check .", "b2"), result("b2")]` -> exit 0 (pending test, no result record, fails open).
- C23 RED: `[edit(), bash("pytest && ruff check .", "b1"), result("b1", "Exit code 1\nFAILED"), bash("ruff check .", "b2"), result("b2")]` -> exit 2. Binds the "test checked first" order in `_receipt_kind`: classified test-first the failed composite is the latest test and blocks; classified lint-first it would be rescued by the later passing lint (exit 0). Fails today (exit 0).
Done when: the file is <=200 lines and `python3 -m pytest tests/test_dod_stop_gate.py -q` is run (expected RED here, see Step 2).

### Step 2 - Command only: prove RED against the unchanged hook
Run `python3 -m pytest tests/test_dod_stop_gate.py -q`. Expected: C17, C18 and C23 FAIL (got exit 0, wanted 2); C19-C22 and all old cases pass. Record the failing ids in the commit message body. If C17 or C18 pass, STOP: the gap does not exist as described; report to the coordinator.

### Step 3 - File: `.claude/hooks/dod-stop-gate.py` (stays <=300 lines)
Action: edit in place; three small changes, nothing else.
1. Replace `_is_receipt` (`:82-91`) with `_receipt_kind(name, tool_input)` returning `"test"`, `"lint"`, `"verifier"` or `None`: Bash -> `"test"` if `TEST_RUN.search(command)`, else `"lint"` if `LINT_RUN.search(command)`, else None (test checked FIRST); Agent/Task with `subagent_type in VERIFIER_AGENTS` -> `"verifier"`; non-dict input -> None. Do not write `return "test"` anywhere else (mutant anchor M11 requires exactly one occurrence, so keep it out of the docstring).
2. `_scan` (`:114-122`): compute `kind` only when `path` is falsy, and on a receipt append `(seq, ident, kind)`; update the docstring to "(edits, receipts, failed ids)" with receipts as `(seq, id, kind)`. `edits` stay 2-tuples.
3. `decide` (`:145-158`): keep `last_edit`, keep `after = [r for r in receipts if r[0] > last_edit]` and `latest_failed = ...` verbatim (existing anchors M3), then add, in this order, these REQUIRED VERBATIM lines (the mutants replace them):
```
    tests = [r for r in after if r[2] == "test"]
    test_failed = bool(tests) and tests[-1][1] in failed                   # M9, M10 (latest test)
    if not after or latest_failed or test_failed:                          # M8 (block verdict)
```
The `context_hot` advisory (M7) stays between the verdict and the block, so a hot context downgrades every reason. Reason text: `test_failed` -> "the latest test run failed (a later lint or reviewer pass does not clear it)"; else `after` -> "the last verification run failed"; else "no verification ran after the last edit". Every failure text still contains the word "failed" (C2 asserts it). Update the module docstring (`:2-7`) to state rules 1-4.
Done when: `python3 -m py_compile` passes; `ruff check .claude/hooks/dod-stop-gate.py` clean (hooks are outside the default ruff scope, hence the explicit path); `wc -l` <= 300; `python3 -m pytest tests/test_dod_stop_gate.py -q` GREEN (C17/C18 now exit 2); old C1-C16 unchanged and green.

### Step 4 - File: `tests/test_dod_stop_gate_mutants.py` (stays <=200 lines)
Add scenarios to `SCENARIOS` (`:23-31`):
- `"test_then_lint"`: the C17 lines, baseline 2.
- `"test_fail_then_pass"`: the C19 lines, baseline 0.
Update M8 and add mutants to `MUTANTS` (`:34-45`; the harness already asserts `src.count(old) == 1` via `mutant_hook`, tests/_dod_stop_fixtures.py:91, so a drifted anchor fails loudly):
- M8 (anchor CHANGES): `if not after or latest_failed or test_failed:` -> `if True:`, scenario `passing`, 0 -> 2.
- M9: `test_failed = bool(tests) and tests[-1][1] in failed` -> `test_failed = False`, scenario `test_then_lint`, 2 -> 0 (the new rule is load-bearing).
- M10: `tests[-1][1] in failed` -> `tests[0][1] in failed`, scenario `test_fail_then_pass`, 0 -> 2 (pins "latest", not "first/any"). To keep the anchor unique use the whole M9 line as the anchor and replace it with `test_failed = bool(tests) and tests[0][1] in failed`.
- M11: `return "test"` -> `return "lint"`, scenario `test_then_lint`, 2 -> 0 (classification is load-bearing: a failed test misfiled as lint is rescued by the later passing lint).
M1-M7 anchors are untouched. Binding proof = every mutant flips its baseline verdict against the unmutated hook; run `python3 -m pytest tests/test_dod_stop_gate_mutants.py -q` and confirm all of M1-M11 pass. Done when: green, file <=200 lines.

### Step 5 - Files: `.claude/hooks/README.md`, `changelog.d/ce-dod-require-pass.md`
- README section `## dod-stop-gate (ships unwired)` (`.claude/hooks/README.md:163-181`): replace the sentence at `:166-168` ("then no later Bash test/lint run or verifier/reviewer subagent call, or a latest run that failed") with the four-rule statement above in 3-4 lines: latest test run must have passed and a later lint/reviewer pass does not clear a failed test; with no test run after the edit, a passing lint or verifier still satisfies the gate. Leave the wiring paragraph (`:176-181`) as is.
- Changelog fragment in the same format as `changelog.d/ce-dod-stop.md` (section header `### Changed`): "`dod-stop-gate.py`: a failed test run after the last code edit now blocks Stop even when a lint run or reviewer call followed it. Still unwired."
Done when: no generated file changes (`python3 scripts/gen-docs.py --check` clean).

## Testing strategy and validation commands
```
python3 -m pytest tests/test_dod_stop_gate.py tests/test_dod_stop_gate_mutants.py tests/test_structure.py tests/test_hook_inventory.py -q
python3 -m pytest tests/ -q
ruff check src/ tests/ scripts/ .claude/operations/scripts/
ruff check .claude/hooks/dod-stop-gate.py tests/test_dod_stop_gate.py tests/test_dod_stop_gate_mutants.py
mypy
python3 scripts/gen-docs.py --check ; python3 scripts/gen-registry.py --check ; python3 scripts/gen-plan-index.py --check
python3 scripts/gen-model-policy.py --check ; python3 scripts/check-context-floor.py --check ; python3 scripts/build-changelog.py --check
shellcheck install.sh .claude/hooks/*.sh
wc -l .claude/hooks/dod-stop-gate.py tests/test_dod_stop_gate*.py
```
Manual smoke (the C17 shape): build the transcript, then `printf '{"transcript_path":"<fixture>"}' | ECC_HOOK_PROFILE=standard python3 .claude/hooks/dod-stop-gate.py; echo $?` -> 2 with "latest test run failed" on stderr.

## Rollback
Revert the single commit (hook, two test files, README section, changelog fragment). The gate is unwired, so no session behaviour changes until the owner wires it. Because this branch is stacked, if `ce/dod-stop` is reworked, rebase this branch rather than cherry-picking.

## Landing order
This branch is cut from `ce/dod-stop` (PR #154, unmerged). Open its PR with base `ce/dod-stop`, or retarget to main immediately after #154 merges; do not merge it into main first (the hook file does not exist there).

## Done when
C17/C18/C23 shown RED against the old hook (Step 2), then green; M1-M11 all flip their baseline; full suite, lint block and the three `--check` generators green; file-size limits held; `.claude/settings.json` untouched.

## Owner decisions (default chosen; plan proceeds on the default)
1. **Must a test run exist?** Default NO: a session with only lint and/or a verifier passing after the edit still passes (rule 4). Alternative: block when code was edited and no test ran (would force a test where none can run; adds a bypass phrase need).
2. **Wiring** stays an owner-only step: add the Stop entry to `.claude/settings.json` after the `reflection-gate.py` entry, a live smoke, and the `"dod-stop-gate": "off"` row in `.claude/profiles/minimal/profile.json`. This plan does not do it (agents do not edit settings files); the owner step is unchanged from `.claude/hooks/README.md:176-181`.

## Risks
- Rule 2 only adds blocks; a false block needs a misclassified failure: a command matching `TEST_RUN` that is not a real test, with a nonzero exit (e.g. `grep pytest log`). The block fires once (`stop_hook_active`) and fails open under `minimal`, error, or deadline. Accepted.
- Residual bypass of rule 2: after a failed full run, ANY later passing `TEST_RUN` match (a one-file subset, `echo pytest`) clears it, because the rule keys on the latest test run, not on the same scope. Accepted, fail-open direction.
- Pipes hide failures (`pytest | tail` returns the tail's status, so a failed test reads as passed): false allow, fail-open direction, unchanged limit.
- Composite commands are classified `test`; a composite failing in its lint half only is reported as a failed test. Message-only impact.
- Tuple shape change (2 -> 3) in `_scan`: only `decide` consumes it; the tests call `decide`/subprocess, not `_scan` (grep of `tests/test_dod_stop_gate*.py` shows none), so no external caller breaks.
- Stacking: lands after PR #154; a review round on #154 can force a rebase here.
- UNVERIFIED: how Claude Code merges two exit-2 Stop hooks (inherited from the parent plan, still an owner wiring smoke).

## Code quality
HANDOFF TO: reviewer
---
Plan File: .claude/plans/plan-ce-dod-require-pass.md
Complexity: Medium
Files Affected: 5
Steps: 5
Risk Level: Low

Single-purpose change in one function trio (`_receipt_kind`, `_scan`, `decide`), `decide` stays pure with injected `read_lines` / `clock` / `context_hot`, no module-level mutable state, hook <=300 lines, test files <=200 lines, one scenario table for mutants, comments only on the new M-tagged lines.
