# Plan: ce-dod-stop - fail-open Definition-of-Done Stop gate (audit row B1, package Q1)

Status: ready for review (round 2: resolves the round-1 REVISE 84 and both critic reports)
Next step: Step 1 (write `.claude/hooks/dod-stop-gate.py`), then Steps 2-3 tests; Steps 4-6 are registration/docs. Nothing in Steps 1-6 touches `.claude/settings.json`.
Tier: 2 (one new hook, three new test files, shared-file edits; no `src/claudekit/security/` path). Not Tier 3 by the size/security rules, but the hook can block session end, so the reviewer should read it as enforcement code.
Verdict: BUILD (ships UNWIRED).

Files: .claude/hooks/dod-stop-gate.py, tests/test_dod_stop_gate.py, tests/test_dod_stop_gate_mutants.py, tests/_dod_stop_fixtures.py, tests/test_structure.py, .claude/hooks/README.md, changelog.d/ce-dod-stop.md, AGENTS.md, README.md, docs/HOOKS.md

(AGENTS.md, README.md and docs/HOOKS.md are written only by `python3 scripts/gen-docs.py`: adding a hook changes exactly those three; `.claude/INDEX.md` does NOT change - measured by the coordinator session. Collision files shared with other round-2 packages: `tests/test_structure.py` (UNWIRED dict), AGENTS.md / README.md / docs/HOOKS.md (generated counts). NOT touched: `dispatch-registry.json`, `tests/gate_red_cases.py`, `lint-baseline.json`, `.claude/settings.json`, `.claude/profiles/*`, `.ai/*`.)

## Agreed rules checked
`ck decide match "Stop hook definition of done"` was run by the coordinator: no project rules match. Global rules checked:
- **G-040** (clean code): APPLIES. Hook <=300 lines, each test file <=200 lines (behaviour / mutants split by job, shared setup in `tests/_dod_stop_fixtures.py`, following the repo's `tests/_*_fixtures.py` / `_*_helpers.py` convention e.g. `tests/_task_checkpoint_helpers.py`), no module-level mutable state (constants only; `decide` takes injected `read_lines`, `clock`, `context_hot`), one helper for repeated checks. Lint gate is part of the validation block.
- **G-010** (no cap stops work on the costliest turn): APPLIES, handled in-plan: the gate downgrades to an advisory when context is at/above `CK_CONTEXT_WARN`, exactly as `reflection-gate.py:567-572` does (Step 1, test case C12, mutant M7).
- **G-017** (implementer subagent builds approved plans): APPLIES to execution only.
- G-041 (Allure story), G-034 (games Godot), G-027 (session goals), G-019 (ask buttons): not applicable, no Java tests, not games, no owner ask in this change.

## Phase 0: design precheck and evidence

Ownership/data model: the hook is a pure function of the Stop payload plus the main session transcript file (`transcript_path`). "Session edited code" = an assistant `tool_use` named `Edit|Write|MultiEdit|NotebookEdit` on a code-extension path. "Verification receipt" = a LATER `tool_use` that is a verification run (Bash test/lint command, or a verifier/reviewer subagent call) whose matching `tool_result` did not fail. The value sits entirely in the hook plus its pin tests; no state file, no event-log kind, no `src/` change. The event log (`src/claudekit/enforcement/eventlog.py:61-72`) only has the kinds `hook_decision` and `delegation_report`: there is NO verification-receipt kind, and `.claude/operations/scripts/tri_state_outcome.py` is a stdin classifier (`classify`, line 53) that writes nothing. A persisted receipt does not exist today, so v1 derives the receipt from the transcript (BACKLOG.md:37 "Depends on: durable receipts" is the reason this is a v1 heuristic; persisted kind = Owner decision 3).

Gap re-check on this worktree (cut from origin/main):
- `.claude/settings.json:299-372` Stop block: `reflection-gate.py --event Stop` at line 359 (entries there have no `timeout` field), `memory-budget.py --event Stop` at 368. Nothing asks "was it verified".
- `.claude/hooks/reflection-gate.py:558-594` DOES block Stop once (`deny(...)` at 588, honours `stop_hook_active` at 566/580) but only on unmet reflection/learning duties; it never checks verification. The audit's "all advisory" is slightly overstated, the gap (no verification check at Stop) is real.
- `.claude/hooks/dispatch-registry.json:49` `"blocking_events": ["PreToolUse"]`: Stop hooks are wired directly in settings.json, not through dispatch, so the new gate gets NO registry row.
- `.ai/BACKLOG.md:34-37` still lists the item open. Owned by package Q10 (`progress-chaosengine.md:59`: "BACKLOG.md:34/:38 drift"), NOT this plan (finding 7 decision, see Owner decision 6).
- ChaosEngine `ce-src/harness/hooks/guard.py` (~470 lines, BACKLOG.md:34) has no Stop handling in the part grepped; only the idea is reused, not code, and a port would break the 300-line cap.
- Reusable local pieces: `delegation-report.py:41` `AGENT_TOOLS = ("Agent", "Task")`; `:42-47` `TEST_RUN`; `:146-160` `_records` JSONL reader; `:170-184` assistant-record `tool_use` scan with id dedup; `reflection-gate.py:541-555` `context_at_warn_line` (importlib of `context-budget-gate.py`, fails open); `context-budget-gate.py:125,127` `TAIL_BYTES = 65536` / `DEFAULT_WARN = 120000` and `:258-271` tail-read idiom (seek to last N bytes, drop leading fragment); `context-budget-gate.py:525` `tool_input.get("file_path") or tool_input.get("notebook_path")` (NotebookEdit uses `notebook_path`); `loop-detect.py:69` minimal-profile idiom.
- Dev-tree caveat: CLAUDE.md says this repo develops under `ECC_HOOK_PROFILE=minimal`, the gate is off under minimal by requirement, so there is no dogfood signal in this tree. Tests force the profile explicitly.

Prior searches: `review-record.py rejections search` and `knowledge-ledger.py search` could not be run (no shell tool in this planning session). UNVERIFIED: no prior-rejection hit checked; the reviewer should run `review-record.py rejections search "stop gate verification receipt"`.

Measured fact (coordinator, not a repo file): in two real `~/.claude-acct-b` transcripts a failed Bash `tool_result` carries `"is_error": true` and its content starts `Exit code N\n...`. The hook uses `is_error` as the signal and the `Exit code N` prefix (N nonzero) as a fallback. Fixtures encode both shapes separately (cases C2, C2b).

## Alternatives considered
1. **Extend `reflection-gate.py` with a verification duty.** Rejected: that file is already large, its Stop path is advisory under `minimal` (726-734), and its duties are receipt-file based; verification is a transcript question. One hook, one job (G-040).
2. **PostToolUse state file** (record edits and test runs as they happen, like `loop-detect.py`). Rejected: extra state, races, a second source of truth; the transcript already is the ordered truth.
3. **Persisted `verification_receipt` event kind** in `eventlog.py`. Deferred (Owner decision 3): touches `src/claudekit/enforcement/`, Tier 3-adjacent; v1 does not need it.
4. **Route through dispatch.** Rejected: `dispatch-registry.json:49` blocks only on PreToolUse.
5. **Fail closed** on internal error. Rejected as default: a broken gate must never trap a session at Stop; kept as Owner decision 1.
6. **Port ChaosEngine `guard.py`** (verification + review + delivery + learning). Rejected: ~470 lines exceeds the 300 cap and re-implements `reflection-gate` duties.
7. **Read the whole transcript.** Rejected: see the size cap below.

## Design decisions (all resolved here)

**Fail-open (hard rule 2 deviation, flagged as Owner decision 1).** Any internal error, unreadable/garbage transcript, missing `transcript_path`, deadline overrun, `stop_hook_active`, or `minimal` profile -> exit 0. Stated in the module docstring.

**Transcript size cap and deadline (BLOCKER fix).**
- Exact cap: `TAIL_BYTES = 8 * 1024 * 1024` (8,388,608 bytes). Choice: TAIL-READ, not skip. Seek to `size - TAIL_BYTES`, read once, decode `errors="replace"`, split on newline, and when the file was truncated DROP the first element unparsed (same idiom and reasoning as `context-budget-gate.py:258-271`: a fragment must never decide a block).
- Why tail is safe: a window can only LOSE an old edit (missed block, fail-open direction). It cannot invent one, because a receipt must come after the last edit, so any edit inside the window has all its possible receipts inside the window too. No false block from truncation.
- Deadline: `DEADLINE_S = 5.0` wall seconds via injected `clock` (default `time.monotonic`), checked once per parsed record; overrun -> exit 0 (fail open) with no message.
- Tests: C13-C15 below plus mutant M6.

**Receipt rules.**
- Code edit paths: `input.file_path` or `input.notebook_path`, ending in `CODE_EXT = (".py", ".sh", ".js", ".jsx", ".ts", ".tsx", ".go", ".rs", ".java", ".kt", ".swift", ".rb", ".c", ".cc", ".cpp", ".h", ".cs", ".gd", ".ipynb")`; paths containing `/.claude/plans/` or `/changelog.d/` are ignored. `.md .json .yaml .toml` are not code.
- Receipt = a `tool_use` after the LAST code edit (compare record sequence numbers) that is (a) Bash whose `command` matches `TEST_RUN` or `LINT_RUN`, or (b) `Agent|Task` (`AGENT_TOOLS`) with `input.subagent_type` in `("verifier", "reviewer", "code-reviewer")`.
- Verdict uses the LATEST receipt after the last edit: if its `tool_result` failed -> block ("last run failed", Owner decision 4 default: yes block, once); if it has no result record yet -> treated as not failed (fail open).
- Failure signal `_failed(block)`: `is_error is True`, OR result text (string content, or the joined `text` of list content) matching `Exit code [1-9][0-9]*` at its start.
- Heuristic limits (accepted, fail-open side): `echo pytest` satisfies the regex; edits made inside a subagent are not in the main transcript.

**Exact `TEST_RUN`.** The hook's `TEST_RUN.pattern` must equal `delegation-report.py:42-47`'s pattern string. That source line 46 is over 100 columns, so the hook splits it across two adjacent literals (adjacent literals concatenate, so `.pattern` is identical):
```
TEST_RUN = re.compile(
    r"(^|[\s;&|(])("
    r"pytest|python3?\s+-m\s+pytest|tox|nox|jest|vitest|mocha|"
    r"(npm|pnpm|yarn|bun)\s+(run\s+)?test|go\s+test|cargo\s+test|"
    r"\S*gradlew\S*\s+(\S+\s+)*\S*test\S*|mvn\s+(\S+\s+)*test|"
    r"swift\s+test|xcodebuild\s+(\S+\s+)*test"
    r")\b")
LINT_RUN = re.compile(r"(^|[\s;&|(])(ruff\s+check|mypy|shellcheck|tsc|eslint)\b")
```
The parity test (C9) compares ONLY `TEST_RUN.pattern`; `LINT_RUN` is hook-local and is not part of parity.

**Two exit-2 Stop hooks sharing `stop_hook_active`.** `reflection-gate.py` (blocks at 588, honours the flag at 566/580) and this gate both treat `stop_hook_active == true` as "already interrupted once, allow". Behaviour: both may block on the first Stop attempt (each writes its own stderr message); on the retry the flag is true for both, so both allow. At most ONE forced pause per stop. Residual risk: UNVERIFIED how Claude Code merges two exit-2 Stop hooks; if it surfaces only one message, the other hook's block is lost on retry (a missed block, fail-open direction, never a trap). Mitigations: the gate's message is self-contained; Owner decision 2 requires a live smoke at wiring; the wiring snippet puts this gate AFTER `reflection-gate` at settings.json:359.

**G-010 high-context downgrade.** Decided: IN. When about to block, `_context_at_warn_line(path)` (importlib of the sibling `context-budget-gate.py`, calling `_context_size(path)` at `context-budget-gate.py:274` and `_threshold("CK_CONTEXT_WARN", DEFAULT_WARN)`, mirroring `reflection-gate.py:541-555`, any exception -> False) is consulted; if true, write the advisory line "dod-stop-gate: context at or above CK_CONTEXT_WARN; Stop block downgraded to advisory" and exit 0.

## Implementation steps

### Step 1 - File: `.claude/hooks/dod-stop-gate.py` (new, <=300 lines, stdlib, py3.9, no module-level mutable state)
Action: create. The following source lines are REQUIRED VERBATIM (4-space indent as shown) because the mutation tests replace them; nothing else may duplicate them:
```
TAIL_BYTES = 8 * 1024 * 1024                                          # M6
    if payload.get("stop_hook_active") or payload.get("stopHookActive"):   # M1
    if (env.get("ECC_HOOK_PROFILE") or "").strip().lower() == "minimal":  # M2
    after = [r for r in receipts if r[0] > last_edit]                      # M3 (ordering)
    if block.get("is_error") is True:                                      # M4 (in _failed)
    if re.match(r"Exit code [1-9][0-9]*", text):                           # M5 (in _failed)
    if not after or latest_failed:                                         # M8 (block verdict)
    if context_hot(path):                                                  # M7
```
Shape: `decide(payload, env, read_lines, context_hot, clock)` returns `(exit_code, message)`; order: non-dict -> 0; M1 guard; M2 guard; no `transcript_path` -> 0; read tail lines (any exception -> 0); scan records in order (assistant `tool_use` blocks, id-deduped; user `tool_result` blocks keyed by `tool_use_id`; clock checked per record); no code edit -> 0; compute `after` (M3) and `latest_failed`; allow when not (M8); `context_hot` (M7) -> advisory 0; else block. `main()` reads stdin JSON, calls `decide` with real `read_tail` (seek idiom above), writes the message to stderr, exits with the code; the whole of `main` is wrapped in try/except -> exit 0.
Block message (stderr, exit 2): `dod-stop-gate: code files were edited this session (<n> files, last: <path>) and <no verification ran after the last edit | the last verification run failed>. Run the tests/lint, or say why not and stop again - this blocks once.`
Done when: file exists, `python3 -m py_compile` passes, `ruff check .claude/hooks/dod-stop-gate.py` clean (pyproject.toml:55-61: line-length 100, rules E,F,W,I so imports must be isort-ordered; hooks are outside the DoD ruff scope per BACKLOG.md:797, hence the explicit path), `wc -l` <= 300.

### Step 2 - Files: `tests/_dod_stop_fixtures.py` and `tests/test_dod_stop_gate.py` (new, each <=200 lines)
`_dod_stop_fixtures.py`: transcript builders (assistant record with `tool_use` block, user record with `tool_result` block, `is_error` or plain-text content), `run_hook(payload, profile, hook_path=...)` subprocess helper loading nothing at module level except constants, and a `load_hook(path)` importlib helper (hyphenated filename).
`test_dod_stop_gate.py` cases (profile forced via env in every subprocess):
- C1 RED: edit `a.py`, no verification -> exit 2, stderr has `dod-stop-gate` and `a.py`.
- C2 RED: edit, then `pytest` whose result has `is_error: true` and text WITHOUT the `Exit code` prefix -> exit 2 ("last run failed").
- C2b RED: edit, then `pytest` result text `Exit code 1\nFAILED` with NO `is_error` field -> exit 2 (fallback path).
- C3 ALLOW: edit, then passing `python3 -m pytest` -> exit 0; also edit then a passing `ruff check` Bash -> exit 0; also edit then verifier `Agent` call with passing result -> exit 0.
- C4 RED (labelled RED, expects exit 2): `pytest` passed BEFORE the last edit -> exit 2 (ordering).
- C5 ALLOW: markdown-only edit; `/.claude/plans/` edit; no edits at all -> exit 0. NotebookEdit with `notebook_path: x.ipynb` and no receipt -> exit 2 (proves `notebook_path` is read).
- C6 ALLOW: red transcript with `stop_hook_active: true` (and `stopHookActive: true`) -> exit 0 (interrupt-once).
- C7 profile: red transcript under `minimal` -> 0; under `standard` and `strict` -> 2.
- C8 fail open: malformed stdin, non-dict JSON, missing `transcript_path`, nonexistent file, binary garbage transcript -> exit 0.
- C9 parity: `load_hook(dod-stop-gate.py).TEST_RUN.pattern == load_hook(delegation-report.py).TEST_RUN.pattern`.
- C12 G-010: red transcript whose last assistant `usage` record has `input_tokens` >= 120000 (`context-budget-gate.py:127`) -> exit 0 and stderr contains `downgraded to advisory`; below the line -> exit 2.
Done when: `python3 -m pytest tests/test_dod_stop_gate.py -q` green, file <=200 lines.

### Step 3 - File: `tests/test_dod_stop_gate_mutants.py` (new, <=200 lines)
Mechanism: helper copies `dod-stop-gate.py` AND `context-budget-gate.py` into a tmp dir (the gate imports its sibling); for each mutant it reads the source, asserts `src.count(old) == 1` (so a drifted anchor fails loudly instead of silently no-op'ing), replaces, writes, runs the named case against the mutant and asserts the verdict FLIPS versus the unmutated hook:
- M1 `if payload.get("stop_hook_active") or payload.get("stopHookActive"):` -> `if False:`; C6 flips 0 -> 2.
- M2 `if (env.get("ECC_HOOK_PROFILE") or "").strip().lower() == "minimal":` -> `if False:`; C7 minimal flips 0 -> 2.
- M3 (SEPARATE ordering mutant) `after = [r for r in receipts if r[0] > last_edit]` -> `after = [r for r in receipts if r[0] > -1]`; C4 flips 2 -> 0.
- M4 (SEPARATE is_error mutant) `if block.get("is_error") is True:` -> `if False:`; C2 flips 2 -> 0.
- M5 `if re.match(r"Exit code [1-9][0-9]*", text):` -> `if False:`; C2b flips 2 -> 0.
- M6 `TAIL_BYTES = 8 * 1024 * 1024` -> `TAIL_BYTES = 1 << 40`; C13 (large-file skip) flips 0 -> 2.
- M7 `if context_hot(path):` -> `if False:`; C12 high-context flips 0 -> 2.
- M8 `if not after or latest_failed:` -> `if True:`; C3 (passing run) flips 0 -> 2.
Also in this file, the size-cap cases (real subprocess unless noted):
- C13 big file, edit outside window: first record = edit `a.py` with no receipt, followed by >9 MiB (9 * 1024 * 1024 bytes) of valid filler assistant text records -> exit 0 and empty stderr (tail window never sees the edit: documented missed-block, fail-open).
- C14 big file, edit inside window: >9 MiB filler THEN the edit record last -> exit 2.
- C15 fragment drop, in-process `decide(..., read_lines=read_tail(path, tail_bytes=N))`: file = one filler line + one edit line of length L (with newline). With `N = L + 10` the window starts 10 bytes inside the filler line (fragment dropped, edit parsed) -> exit 2; with `N = L - 5` the window starts inside the edit line, that fragment is dropped unparsed -> exit 0 (a half-line never decides a block).
- C16 deadline: `decide` with an injected `clock` that jumps past `DEADLINE_S` after the first record on a red transcript -> exit 0.
Done when: `python3 -m pytest tests/test_dod_stop_gate_mutants.py -q` green (every mutant verdict flips; every anchor found exactly once), file <=200 lines.

### Step 4 - File: `tests/test_structure.py`
Action: add one row to `TestHookWiringIsHonest.UNWIRED` (`tests/test_structure.py:226`): `"dod-stop-gate.py": "ships unwired; owner wires it into settings.json Stop (see .claude/hooks/README.md)"`. Without it the wiring-honesty (`:339-384` checks) and `tests/test_hook_inventory.py` classification tests fail. Done when: `python3 -m pytest tests/test_structure.py tests/test_hook_inventory.py -q` green.

### Step 5 - File: `.claude/hooks/README.md`
Action: add a short section: what the gate checks, unwired status, fail-open design, the 8 MiB tail cap and 5 s deadline, and the exact owner wiring snippet - a new entry in the `Stop` array in `.claude/settings.json`, same shape as line 359 but running `python3 "$ROOT/.claude/hooks/dod-stop-gate.py"`, placed AFTER the reflection-gate entry (no dispatch row). Owner follow-ups at wiring time: live smoke (confirm `is_error` shape and how two exit-2 Stop hooks surface), add `"dod-stop-gate"` to `tests/gate_red_cases.py` `ALLOWED` only if `blocking_hooks()` at `tests/gate_red_proof.py:34` starts seeing it (not needed while unwired), and a `.claude/profiles/minimal/profile.json` row `"dod-stop-gate": "off"`.

### Step 6 - Files: `changelog.d/ce-dod-stop.md`, then regenerate docs
Action: write the fragment (Added: unwired DoD Stop gate; owner wires). Then run `python3 scripts/gen-docs.py` (regenerates AGENTS.md, README.md, docs/HOOKS.md only; never hand-edit), then `python3 scripts/gen-docs.py --check`. If `git status` shows any other generated path changed (e.g. `.claude/INDEX.md`), add it to `Files:` before committing.

## Testing strategy and validation commands
```
python3 -m pytest tests/test_dod_stop_gate.py tests/test_dod_stop_gate_mutants.py tests/test_structure.py tests/test_hook_inventory.py -q
python3 -m pytest tests/ -q
ruff check src/ tests/ scripts/ .claude/operations/scripts/
ruff check .claude/hooks/dod-stop-gate.py tests/test_dod_stop_gate.py tests/test_dod_stop_gate_mutants.py tests/_dod_stop_fixtures.py
mypy
python3 scripts/gen-docs.py --check ; python3 scripts/gen-registry.py --check
shellcheck install.sh .claude/hooks/*.sh
wc -l .claude/hooks/dod-stop-gate.py tests/test_dod_stop_gate*.py tests/_dod_stop_fixtures.py
```
Manual smoke: `printf '{"transcript_path":"<fixture>","stop_hook_active":false}' | ECC_HOOK_PROFILE=standard python3 .claude/hooks/dod-stop-gate.py; echo $?` -> 2 on the red fixture.

## Rollback
Delete `dod-stop-gate.py`, the three test files, the UNWIRED row, the README section and the changelog fragment; re-run gen-docs. It ships unwired, so no session behaviour changes until the owner wires it; un-wiring is deleting one settings.json entry.

## Done when
Hook + tests + UNWIRED row + docs + changelog merged; full suite, lint block and gen-docs check green; red cases and all eight mutants prove the gate can fail; size cap, fragment drop and deadline each pinned by a test; nothing in settings.json or dispatch-registry changed.

## Owner decisions (default chosen; plan proceeds on the default)
1. **Stop stays fail open?** Default YES: exit 0 on internal error, unreadable transcript, deadline overrun, `stop_hook_active`, or `minimal`, deviating from hard rule 2 (blocking hooks fail closed). Require fail-closed instead?
2. **Wiring.** Default: ships unwired; owner wires later at `standard`/`strict` (off under `minimal`), after a live smoke of the two-Stop-hooks interaction.
3. **Receipt source.** Default: v1 reads the transcript; a persisted `verification_receipt` event kind (touches `src/claudekit/enforcement/eventlog.py`) is a later package.
4. **Does a FAILED last verification block?** Default YES (once); alternative: only a missing run blocks.
5. **G-010 downgrade.** Default: downgrade to advisory at `CK_CONTEXT_WARN`, as reflection-gate does.
6. **BACKLOG / SESSION_STATE / CHANGELOG_AI.** Default: not in Q1. `.ai/BACKLOG.md:34-37` is owned by Q10 (`progress-chaosengine.md:59`); `.ai/SESSION_STATE.md` and `.ai/CHANGELOG_AI.md` get one coordinator entry at the end of the round, to avoid seven packages colliding on the same files.

## Risks
- Interplay with `reflection-gate` Stop block: see "Two exit-2 Stop hooks" above; UNVERIFIED how Claude Code merges two exit-2 hooks; worst case is a missed block, never a trap.
- Heuristic receipt: the regex can be satisfied by an unrelated command (false allow); subagent-made edits are invisible (main transcript only). Accepted, fail-open direction.
- Tail window can hide an old edit (missed block by design, test C13); it cannot create a false block (reasoning above, test C15).
- `is_error` shape is measured in two real transcripts (coordinator), not in a repo fixture; a live smoke after wiring is required.
- Importing `context-budget-gate.py` via importlib couples two hooks; any failure fails open (False), and mutant M7 plus C12 pin the behaviour.
- Hook ordering/count: the UNWIRED row keeps `reachable` counts honest; gen-docs counts change by design (AGENTS.md, README.md, docs/HOOKS.md).

## Code quality
Single-purpose hook, `decide` pure with injected `read_lines` / `clock` / `context_hot`, no module-level mutable state, hook <=300 lines, each test file <=200 lines, shared setup in `tests/_dod_stop_fixtures.py`, comments only for the fail-open and tail-read rationale.
