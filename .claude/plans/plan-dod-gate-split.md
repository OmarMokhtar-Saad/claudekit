# Implementation Plan: split dod-stop-gate.py by job (pure refactor, no behaviour change)

## Status / next step
- **Status:** in review (draft 2; worktree `claudekit-dod-split`, branch `refactor/dod-gate-split`, base main 7b1cc4f8)
- **Next step:** Step 0 - plan lines 75-81
- **Step map:** Step 0 baseline -> 75-81; Step 1 dod_paths -> 82-88; Step 2 dod_report -> 89-95; Step 3 dod_loaders -> 96-102; Step 4 gate rewire -> 103-109; Step 5 test plumbing -> 110-116; Step 6 pin test -> 117-123; Step 7 docs -> 124-130; Step 8 validation -> 131-137
- **Open owner decisions:** none

Tier: 3

Files:
- `.claude/hooks/dod-stop-gate.py`
- `.claude/hooks/dod_paths.py`
- `.claude/hooks/dod_report.py`
- `.claude/hooks/dod_loaders.py`
- `.claude/hooks/README.md`
- `tests/_dod_stop_fixtures.py`
- `tests/test_dod_stop_gate_config.py`
- `tests/test_hook_inventory.py`
- `tests/test_dod_gate_split.py`
- `.ai/CHANGELOG_AI.md`
- `.ai/SESSION_STATE.md`

(11 paths; `dod_paths.py`, `dod_report.py`, `dod_loaders.py`, `tests/test_dod_gate_split.py` are new, confirmed absent from `.claude/hooks/` by grep. No deletions. Every other `tests/test_dod_stop_gate*.py`, including both mutant files, is NOT edited: that is how "no change to test semantics" is kept.)

## Agreed rules checked
- **G-040** (clean new code: no module-level mutable state; split sources over ~300 lines by job): touched, it is the reason for this plan. Kept: the three new modules hold only tuples, compiled regexes, strings and pure functions; Step 6 pins this by AST and pins every dod_* module <= 300 lines.
- **G-036** (independent work in parallel): not touched.
- **G-041, G-042, G-034, G-019:** not touched (no Allure, UI, game tests or owner asks).
- **UNVERIFIED:** `ck decide match` and the two Phase 0 scripts (`review-record.py rejections search`, `knowledge-ledger.py search`) were not run: this planning session had no shell tool. Substitute: a Grep of `.claude/{knowledge,decisions,reports,operations}` for `dod-stop-gate|dod_` found no hits (a miss is unknown, not evidence). The reviewer should run both scripts with "dod stop gate split mutant anchors" before approving.

## Phase 0 design precheck
Ownership model: `dod-stop-gate.py` is one leaf Stop hook (wired `.claude/settings.json:386`, registered `.claude/hooks/dispatch-registry.json:115`) that already delegates two jobs to sibling helpers imported with a line-start `import` (`dod_cmd.py` command text, `dod_checks.py` extra checks; gate lines 26-27). Three more jobs are still inline: edit-path detection, message wording, sibling-module loading. The value of the split also sits in four files that name siblings: the mutant harness (`tests/_dod_stop_fixtures.py:115-127`), the config-test copy (`tests/test_dod_stop_gate_config.py:15-17`), the inventory classifier (`tests/test_hook_inventory.py:26-31`) and gen-docs' structural helper detection (`scripts/gen-docs.py:119-140`). The model covers all of them. The constraint that shapes the split: the mutant tests anchor on literal strings in the gate file, so verdict-bearing code (receipt scan, failure detection, block decision, `return 2` paths in `decide` flow) stays in the gate; only unanchored jobs move.

## Overview
`.claude/hooks/dod-stop-gate.py` is 299 lines against the ~300 limit (G-040). Move three unanchored jobs byte-for-byte into `dod_paths.py`, `dod_report.py`, `dod_loaders.py`, taking the gate to about 220 lines (about 80 of headroom), with no behaviour change, and make the test copy lists glob `dod_*.py` so future siblings cannot break mutants.

### Module layout (what moves where)

| New module (~lines) | Job | Moves from gate (current line) | Becomes |
|---|---|---|---|
| `dod_paths.py` (~40) | which tool calls are code edits | `EDIT_TOOLS` 33, `CODE_EXT` 36-38, `IGNORED_PARTS` 39, `_code_path` 97-103, `_edit_path` 106-109, `_bash_edit_path` 112-117 | `EDIT_TOOLS`, `CODE_EXT`, `IGNORED_PARTS`, `code_path`, `edit_path`, `bash_edit_path`; imports `dod_cmd` |
| `dod_report.py` (~45) | wording of the Stop message | `ADVISORY` 51-52, `why`/`verify_msg` text 220-229, advisory join 237, `_compose` 241-251 | `ADVISORY`, `verify_message(edits, has_receipts, test_failed)`, `advisory(blocks, warns)`, `compose(verify_msg, blocks, warns)`; stdlib-free |
| `dod_loaders.py` (~38) | lazy import of sibling hook modules by path | `_context_at_warn_line` 254-266, `_load_reflection` 269-281 | `context_at_warn_line`, `load_reflection`; same importlib idiom, same `_ck_context_budget` / `_ck_reflection` names, same `Path(__file__).resolve().parent` lookup |

Stays in the gate (about 220 lines): docstring, `sys.path.insert` + imports, `TAIL_BYTES`, `DEADLINE_S`, `AGENT_TOOLS`, `VERIFIER_AGENTS`, `TEST_RUN`, `LINT_RUN`, `read_tail`, `_failed`, `_FALSE_WORDS` + `_stop_active`, `_receipt_kind`, `_blocks`, `_scan`, `decide`, `main`. Imports: gate -> {dod_checks, dod_cmd, dod_paths, dod_report, dod_loaders}; dod_checks -> dod_cmd; dod_paths -> dod_cmd; dod_report, dod_loaders -> stdlib. No cycles. `_stop_active` stays because the M1 anchor is the literal call line `if _stop_active(payload):` (`tests/test_dod_stop_gate_mutants.py:39`); renaming it needs a test edit.

### How each constraint is kept (file:line evidence)

| Constraint | Evidence it holds |
|---|---|
| Mutant anchors stay exactly once in the gate (`mutant_hook` asserts `src.count(old) == 1`, `tests/_dod_stop_fixtures.py:124`) | `if context_hot(path):` (gate 236), `if not after or latest_failed or test_failed:` (219), `test_failed = bool(tests) and tests[-1][1] in failed` (217) are in `decide`, which stays; only the BODY of the 219 block (220-229) is replaced by one call, so the anchor line is untouched (`tests/test_dod_stop_gate_mutants.py:47-53`). Every other anchor also stays untouched: M1 `if _stop_active(payload):` 196, M2 `if env.get("ECC_HOOK_PROFILE") == "minimal":` 198, M3 `after = [r for r in receipts if r[0] > last_edit]` 214, M4 `if block.get("is_error") is True:` 71, M5 `if re.match(r"Exit code [1-9][0-9]*", text):` 77, M11 `return "test"` 135, M6 `TAIL_BYTES = 8 * 1024 * 1024` 31 (`...mutants.py:74`), `except (ValueError, RecursionError):` 163 (`tests/test_dod_stop_gate_edits.py:46`), `dod_checks.evaluate(` 231 (`tests/test_dod_stop_gate_aggregate.py:74`), D3 `VERIFIER_AGENTS = ("verifier", "reviewer", "code-reviewer")` 35 and D11 `|tsc|eslint)` 50 (`tests/test_dod_stop_gate_mutants_audit.py:8-11`). The gate's new docstring/comments must not repeat any anchor string. |
| New siblings are copied into the mutated copy | `mutant_hook` copies named files (`tests/_dod_stop_fixtures.py:119-122`). Step 5 replaces the `dod_cmd.py`/`dod_checks.py` lines with `for sibling in HOOKS.glob("dod_*.py"): shutil.copy(sibling, directory)`, keeping `context-budget-gate.py` and `reflection.py`. Same in `tests/test_dod_stop_gate_config.py:15-17`. `tests/test_dod_stop_gate_review.py:90-96` reuses `mutant_hook`, so it inherits the fix. |
| `AGENT_TOOLS` unique in the gate (mutant D2, `tests/test_dod_stop_gate_mutants_audit.py:6`) | `AGENT_TOOLS = ("Agent", "Task")` (gate 34) and its user `_receipt_kind` (137) stay. New modules never define or mention it; `dod_checks.py:15` keeps its own copy as today. Step 6 asserts the count is exactly 1. |
| `CK_DOD_TEST_HOOK` override | Read only by the fixture runner (`tests/_dod_stop_fixtures.py:77`). The gate finds siblings via `sys.path.insert(0, Path(__file__).resolve().parent)` (gate 25), unchanged, so a pointed-at copy works when the new modules sit beside it (the `dod_*.py` glob provides that for mutant copies and `_copy`). Step 8 runs the suite once with the override pointing at a `cp -R` of the hooks dir. |
| `_context_at_warn_line` importlib idiom | Moved verbatim to `dod_loaders.py`; `__file__` there resolves to the same hooks dir. Same `try/except Exception -> False`, same spec name. Covered by the M7 `hot` scenario (`tests/test_dod_stop_gate_mutants.py:29`) and the advisory test (`tests/test_dod_stop_gate_aggregate.py:69`). `load_reflection` keeps `sys.modules["_ck_reflection"] = mod`; covered by `tests/test_dod_stop_gate_learning.py`. |
| stdout `systemMessage` (exit 0), stderr (exit 2), fail-open | `main` (gate 284-295) is untouched; `decide` keeps its outer `except Exception -> (0, "")` (203-206) and the `dod_checks.evaluate` guard (230-234). `compose`/`advisory` return identical `(code, message)`. Covered by `tests/test_dod_stop_gate_aggregate.py:42-69`, `..._delivery.py:38-44`, `..._review.py:34-39`, `..._learning.py:51-56` and the Step 0 golden diff. |
| Source-scanning tests that read hook text | `tests/test_advisory_hook_timeouts.py:63-69` scans only PostToolUse entries from settings.json for a literal `return 2`/`exit 2` (`python_blocks`, :29-44); the gate is a Stop hook (`settings.json:386`), so moving `return 2` into `dod_report.compose` cannot trip it. `tests/test_silent_failure_lint.py` lists hooks by name (:45-51) and does not name any `dod` file (grep: 0 hits). Both are still run in Step 8. |
| `tests/test_hook_inventory.py` | `HELPER` (:26-31) feeds `unclassified` (:75-78); Step 5 adds the three names with the `# imported by dod-stop-gate.py` comment, like `dod_cmd.py`. |
| `test_structure` UNWIRED lists, gen-docs hook counts | NOT edited. Helpers are excluded structurally: `scripts/gen-docs.py:92-143` `_is_helper_module` is True for a `.py` that a sibling imports with a line-start `import <stem>` (`import_pat`, :119-120). `tests/test_structure.py:250-255` publishes `not _is_helper_module`, and `UNWIRED` (:226) lists hooks only. The gate imports each new module on its own `import dod_x  # noqa: E402` line, as it does `dod_cmd`, so counts stay. `ck doctor`'s helper check (`src/claudekit/cli/main.py:265-286`) only matches `.py` files invoked by path from `*.sh` hooks, which does not apply to Python-imported helpers (no change, same as `dod_cmd`). |
| `.claude/hooks/README.md` | Section :166-195 names `dod_checks.py` only; Step 7 adds a short module-layout note. Counts live in generated docs, none in this file. |
| Installers copy the new files | Structural copy, pinned by `tests/test_hook_delivery.py:106-124`; `src/` names no `dod_*` file (grep: none). |
| No module-level mutable state (G-040) | New modules: tuples, compiled regexes, strings, functions only. Step 6 asserts no top-level list/dict/set (literal or comprehension) via AST. Loaders build the module object inside the function, cached nowhere. |

## Scope
- **In Scope:** the eleven files above.
- **Out of Scope:** any wording, regex, constant, threshold, env-var or exit-code change; `dod_cmd.py`, `dod_checks.py`, `reflection.py`, `context-budget-gate.py` (read only); `settings.json`, `dispatch-registry.json`, `src/`, `docs/`; every existing `test_dod_stop_gate*.py` except the two plumbing files; a `changelog.d/` fragment (no user-visible change; say so in the commit body).

## Prerequisites
- Plan reviewed (>= 90) and approval recorded so plan-gate lets Edit/Write touch the Files list.
- Work in this worktree on `refactor/dod-gate-split`; pytest via `PYTHONPATH=src /usr/bin/python3 -m pytest -q -p no:cacheprovider`. No full suite (owner rule).

## Implementation Steps

### Step 0: Baseline snapshot (no repo edit)
- **File:** none written to the repo (scratchpad only)
- **Action:** Read-only
- **Description:** freeze old behaviour for a byte-for-byte diff.
- **Details:** `cp -R .claude/hooks <scratchpad>/old-hooks`. Write `<scratchpad>/golden.py` with the Write tool (Bash cap is 1500 chars): it puts `tests/` on `sys.path`, imports `_dod_stop_fixtures`, builds transcripts for every entry of `SCENARIOS` (`tests/test_dod_stop_gate_mutants.py:23-35`) plus: review block (`CK_DOD_REVIEW=block` with a push after the edit, as in `tests/test_dod_stop_gate_review.py`), delivery warn, learning block (`tests/test_dod_stop_gate_learning.py:51-56`), hot + review advisory, `minimal`, `stop_hook_active`, empty stdin, missing `transcript_path`; runs `run_hook_io(..., hook_path=<dir>/dod-stop-gate.py)` and dumps `(code, stdout, stderr)` per case as JSON. Run it on `old-hooks` -> `golden-before.json`. Record `wc -l .claude/hooks/dod-stop-gate.py` (expect 299). Run the baseline command (Validation) and confirm green.
- **Done when:** `golden-before.json` exists and the baseline is green.

### Step 1: Create `dod_paths.py`
- **File:** `.claude/hooks/dod_paths.py`
- **Action:** Create
- **Description:** edit-path detection, moved out of the gate.
- **Details:** docstring `"""dod_paths: which tool calls are code edits, for dod-stop-gate.py (imported by it)."""`, `import dod_cmd`. Copy verbatim from the gate `EDIT_TOOLS` (33), `CODE_EXT` (36-38), `IGNORED_PARTS` (39), then `code_path` (97-103), `edit_path` (106-109), `bash_edit_path` (112-117); drop the leading underscore, rename the internal `_code_path(` calls, keep bodies.
- **Done when:** `/usr/bin/python3 -c "import sys; sys.path.insert(0, '.claude/hooks'); import dod_paths"` succeeds; ruff clean.

### Step 2: Create `dod_report.py`
- **File:** `.claude/hooks/dod_report.py`
- **Action:** Create
- **Description:** message wording, moved out of the gate.
- **Details:** docstring `"""dod_report: Stop-message wording for dod-stop-gate.py (imported by it)."""`, no imports. `ADVISORY` verbatim (gate 51-52). `verify_message(edits, has_receipts, test_failed)`: the text of gate 220-229 with the same three `why` branches (`test_failed` / `has_receipts` / else), `len({e[1] for e in edits})`, `edits[-1][1]`, same `%` format and trailing "Run the tests/lint, or say why not and stop again - this blocks once.". `advisory(blocks, warns)` = `ADVISORY + "".join("; " + f for f in blocks + warns)` (gate 237). `compose(verify_msg, blocks, warns)` = gate 241-251 verbatim.
- **Done when:** import succeeds; ruff clean.

### Step 3: Create `dod_loaders.py`
- **File:** `.claude/hooks/dod_loaders.py`
- **Action:** Create
- **Description:** lazy sibling-module loading, moved out of the gate.
- **Details:** docstring `"""dod_loaders: load sibling hook modules by path for dod-stop-gate.py (imported by it)."""`; `import importlib.util`, `import sys`, `from pathlib import Path`. `context_at_warn_line(path)` = gate 254-266 verbatim; `load_reflection()` = gate 269-281 verbatim (both keep "Never raises").
- **Done when:** import succeeds; ruff clean.

### Step 4: Rewire the gate (299 -> about 220 lines)
- **File:** `.claude/hooks/dod-stop-gate.py`
- **Action:** Modify (one pass, so the file is never half-converted)
- **Description:** import the three modules, delete what moved, change call sites.
- **Details:** (a) after `import dod_cmd  # noqa: E402` (27) add `import dod_loaders  # noqa: E402`, `import dod_paths  # noqa: E402`, `import dod_report  # noqa: E402` (one per line). (b) Delete 33, 36-39, 51-52, 97-117, 241-252, 254-282; drop `import importlib.util` (17) only if ruff shows it unused. (c) `_scan`: 170 `_edit_path(` -> `dod_paths.edit_path(`; 174 `_bash_edit_path(` -> `dod_paths.bash_edit_path(`. (d) `decide`: replace the body 220-229 of the `if not after or latest_failed or test_failed:` block with `verify_msg = dod_report.verify_message(edits, bool(after), test_failed)`; 232 `_load_reflection` -> `dod_loaders.load_reflection` (the `dod_checks.evaluate(` text is unchanged); 237 -> `return 0, dod_report.advisory(blocks, warns)`; 238 -> `return dod_report.compose(verify_msg, blocks, warns)`. Keep the `# M1 ... # M10` comments. (e) `main` 287: `_context_at_warn_line` -> `dod_loaders.context_at_warn_line`. (f) Docstring: add one sentence naming the helper modules, with no anchor string in it. Leave every anchor line in the table above byte-identical.
- **Done when:** `wc -l` <= 240 (target ~220); `ruff check` on the gate clean; the Step 0 golden script runs.

### Step 5: Test plumbing (copy lists and inventory)
- **File:** `tests/_dod_stop_fixtures.py`, `tests/test_dod_stop_gate_config.py`, `tests/test_hook_inventory.py`
- **Action:** Modify
- **Description:** make the siblings reach mutant copies and the inventory.
- **Details:** `tests/_dod_stop_fixtures.py:119-122`: keep the `context-budget-gate.py` and `reflection.py` copy lines; replace the `dod_cmd.py` and `dod_checks.py` lines with a `for sibling in HOOKS.glob("dod_*.py"):` loop that copies each; update the docstring (:116) to say "and its sibling modules"; leave :124 (`src.count(old) == 1`) as is. `tests/test_dod_stop_gate_config.py:15-17`: the same glob loop plus `("dod-stop-gate.py", "reflection.py", "context-budget-gate.py")`. `tests/test_hook_inventory.py:30-31`: add `"dod_paths.py"`, `"dod_report.py"`, `"dod_loaders.py"` to `HELPER`, each with `# imported by dod-stop-gate.py`.
- **Done when:** `tests/test_dod_stop_gate_config.py` and `tests/test_hook_inventory.py` pass.

### Step 6: Pin test
- **File:** `tests/test_dod_gate_split.py`
- **Action:** Create (<= 80 lines)
- **Description:** pins in the style of `tests/test_validator_split.py:34-45`.
- **Details:** (1) parametrized: `dod-stop-gate.py`, `dod_cmd.py`, `dod_checks.py`, `dod_paths.py`, `dod_report.py`, `dod_loaders.py` are each <= 300 lines; the gate <= 240. (2) For each new module, `scripts/gen-docs.py` `_is_helper_module(path, files)` is True (load gen-docs as `tests/test_hook_count.py:20-26` does) and its name is absent from the published hook set. (3) AST: no top-level `Assign`/`AnnAssign` in the three new modules has a `List`, `Dict`, `Set`, `ListComp`, `DictComp` or `SetComp` value. (4) `AGENT_TOOLS = ("Agent", "Task")` occurs exactly once in the gate source. (5) AST import scan: none of the new modules imports `dod-stop-gate` or `dod_checks`.
- **Done when:** passes, and each assertion is shown to fail once against a deliberately violating scratch copy (Step 8 negative control).

### Step 7: Docs
- **File:** `.claude/hooks/README.md`, `.ai/CHANGELOG_AI.md`, `.ai/SESSION_STATE.md`
- **Action:** Modify
- **Description:** record the layout and the rule.
- **Details:** README dod-stop-gate section (near :178): two lines listing the modules (gate = verdict + transcript scan; `dod_cmd` command text; `dod_paths` edit paths; `dod_report` message wording; `dod_loaders` sibling loads; `dod_checks` extra checks) and "verdict-bearing code stays in the gate because the mutant tests anchor on it". No counts. `.ai/CHANGELOG_AI.md`: one entry (what moved, gate 299 -> ~220, no behaviour change, anchors preserved, copy list now a `dod_*.py` glob). `.ai/SESSION_STATE.md`: one line in the current-state block.
- **Done when:** `python3 scripts/gen-docs.py --check` passes.

### Step 8: Validation and mutant proof
- **File:** none written
- **Action:** Verify
- **Description:** run the commands below; do the negative controls in a scratch copy only.
- **Details:** see Validation commands. Negative controls (scratch `cp -R` of the hooks dir, discarded): (i) delete `dod_paths.py` from the copy and run the gate against a mutant built from it: it must exit 1 (import error), proving the sibling copy is load-bearing; (ii) paste a `[]` module-level assignment into a scratch `dod_report.py` and a 320-line file to see Step 6 fail.
- **Done when:** all commands green, golden diff empty.

## Testing Strategy
- Depth: Tier 3 (+0): behaviour-preserving refactor; regression net plus byte-diff plus mutants.
1. The ten existing `test_dod_stop_gate*.py` files run unmodified (only the two plumbing files from Step 5 changed); many assert exact message prefixes, channel and exit code (`..._aggregate.py:42,49,55,61,69`).
2. Golden diff Step 0 vs Step 8: identical `(code, stdout, stderr)` for every scenario, covering message text the suite checks only by prefix.
3. Mutant proof: M1-M11 (`test_mutant_flips_verdict`, `...mutants.py:64-68`), M6, the recursion mutant (`edits.py:45`), the aggregate (`:74`) and review (`:90-104`) mutants and D2/D3/D11 all run through `mutant_hook` on the split tree. Each asserts the baseline verdict then the flipped verdict, and `mutant_hook` asserts a unique anchor, so a drifted or non-binding anchor fails loudly ("mutant anchor drifted").
4. New pin test (Step 6) plus negative controls.
5. Inventory/structure/count/delivery tests for classification and install.

### Validation commands
```
PYTHONPATH=src /usr/bin/python3 -m pytest -q -p no:cacheprovider tests/test_dod_stop_gate*.py tests/test_hook_inventory.py tests/test_structure.py tests/test_dod_gate_split.py tests/test_hook_count.py tests/test_advisory_hook_timeouts.py tests/test_silent_failure_lint.py
PYTHONPATH=src /usr/bin/python3 -m pytest -q -p no:cacheprovider tests/test_hook_delivery.py -k "assets_installed or python_hooks_installed"
ruff check src/ tests/ scripts/ .claude/operations/scripts/ .claude/hooks/dod-stop-gate.py .claude/hooks/dod_paths.py .claude/hooks/dod_report.py .claude/hooks/dod_loaders.py
python3 scripts/gen-docs.py --check
wc -l .claude/hooks/dod-stop-gate.py .claude/hooks/dod_*.py
```
Mutant step: `PYTHONPATH=src /usr/bin/python3 -m pytest -q -p no:cacheprovider tests/test_dod_stop_gate_mutants.py tests/test_dod_stop_gate_mutants_audit.py tests/test_dod_stop_gate_edits.py tests/test_dod_stop_gate_aggregate.py tests/test_dod_stop_gate_review.py`, then Grep (`output_mode: count`) each anchor in the gate and confirm 1: `if _stop_active(payload):`, `if env.get("ECC_HOOK_PROFILE") == "minimal":`, `after = [r for r in receipts if r[0] > last_edit]`, `if block.get("is_error") is True:`, `if re.match(r"Exit code`, `if context_hot(path):`, `if not after or latest_failed or test_failed:`, `test_failed = bool(tests) and tests[-1][1] in failed`, `return "test"`, `TAIL_BYTES = 8 * 1024 * 1024`, `except (ValueError, RecursionError):`, `dod_checks.evaluate(`, `AGENT_TOOLS = ("Agent", "Task")`, `VERIFIER_AGENTS = (`, `|tsc|eslint)`.
Override check: run the first command once with `CK_DOD_TEST_HOOK=<cp -R copy of .claude/hooks>/dod-stop-gate.py`. Golden diff: rerun `golden.py` on `.claude/hooks` -> `golden-after.json`; `diff golden-before.json golden-after.json` empty.

## Rollback Plan
Revert the single refactor commit, or `git restore` the seven modified files (gate, README, `_dod_stop_fixtures.py`, `test_dod_stop_gate_config.py`, `test_hook_inventory.py`, both `.ai` files) and remove the four new files while still uncommitted. No data, schema or settings migration is involved.

## Risk Assessment
- **High Risk:** an anchor string drifts and a mutant test goes vacuous. Mitigated: `mutant_hook` asserts a unique anchor; anchor lines are listed and left byte-identical; Step 8 greps all of them.
- **Medium Risk:** a missing sibling (install or test copy omits a `dod_*` file) makes the gate raise ImportError, exit 1 (not a block). The same hazard exists today for `dod_cmd`/`dod_checks`; the installer copy is structural (`tests/test_hook_delivery.py:106-124`) and the glob covers tests.
- **Medium Risk (fail-open parity):** the moved loaders keep their own `try/except`; `verify_message`/`compose` run inside `decide`, whose caller `main` catches everything (gate 294-295), as before.
- **Low Risk:** blast radius. The gate is a leaf (only tests import it, `tests/_dod_stop_fixtures.py:16`). UNVERIFIED: `project-graph.py hubs`/`query` not run (no shell).
- **Low Risk:** prior searches not run (see Agreed rules); a miss is unknown.
- Stop-and-ask check: a clean split IS possible without changing test semantics. The only test edits add copied files in two plumbing files; no assertion changes.

## Code Quality
- `dod_paths` - single responsibility: classify a tool call's written path as a code edit.
- `dod_report` - single responsibility: build the Stop message text and (code, message) pairs.
- `dod_loaders` - single responsibility: import sibling hook modules by path, never raising.
- New cases are added by: new sibling `dod_*.py` (the test copy lists glob them), not by growing the gate.
- Limits: moved functions are all <= 50 lines, complexity <= 10, <= 5 params, nesting <= 4 (copied unchanged); the three new modules and the gate are each <= 300 lines (G-040), pinned in Step 6; the new test file stays under 200 lines.
- Over-limit functions touched: none (`decide` shrinks by ~9 lines).

HANDOFF TO: reviewer
---
Plan File: .claude/plans/plan-dod-gate-split.md
Complexity: Medium
Files Affected: 11
Steps: 9 (Step 0 and Step 8 write nothing)
Risk Level: Medium
