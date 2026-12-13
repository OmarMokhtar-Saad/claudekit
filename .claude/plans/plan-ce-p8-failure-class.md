# Plan: P8 Failure classifier (product vs non-product) for the fix loops

Status: revised after review round 1 (REVISE 88: prior-search citations, prompt-pinning tests, executed mutation proof, line ranges, PIPESTATUS, rate limit/index.lock samples, plan-gate tier check). Ready for re-review. Next step: Step 1 (fixtures first, then the script). No step started.
Tier: 2
Files: .claude/operations/scripts/failure-classify.py, tests/test_failure_classify.py, tests/test_failure_classify_wiring.py, tests/fixtures/failure_samples.md, .claude/agents/build-error-resolver.md, .claude/commands/build-fix.md, .claude/skills/autonomous-loop/SKILL.md, .claude/agents/loop-operator.md, .claude/commands/loop-start.md, .claude/skills/systematic-debugging/SKILL.md, CHANGELOG.md, .ai/CHANGELOG_AI.md, .claude/plans/plan-ce-p8-failure-class.md, .claude/lint-baseline.json

Worktree: `/Users/omarmokhtar/IdeaProjects/claudekit-ce-p8-failure-class` (branch `ce/p8-failure-class`, from origin/main).

Step line ranges (read these windows, not whole files): build-error-resolver.md 61-77, 96-102, 120-126, 140-147 (Anti-Patterns/NEVER list) · build-fix.md 55-82, 101-114, 116-125 · autonomous-loop/SKILL.md 22-37, 57-66 · loop-operator.md 29-41, 75-82 (Phase 2), 112-124 · loop-start.md 62-85, 76-80 (Monitoring responsibilities) · systematic-debugging/SKILL.md 39-75.

## Goal

Before any agent edits code to repair a failing build or test, classify the failure as product (a code defect, fix loop proceeds), non-product (environment: missing binary, network, permission, port in use, timeout, resource, toolchain, flake; no code edits, report/escalate) or unknown (diagnose first, do not assume either). Ship a small stdlib classifier with a unit-tested pattern table, plus prompt changes that make the fix loops consult it.

## Phase 0: Design precheck

Ownership/data model: the classifier is a pure function `(output text, optional exit status) -> {class, category, action, evidence, confidence}` shipped as an ops script (the same shape as `.claude/operations/scripts/learn-verify.py`: CLI, JSON on stdout, stdlib, fails soft). It owns no state. Its value reaches agents only through the prompts that call it, so the prompt files are in `Files:` on purpose: a classifier no loop consults has zero value. Those files are the five fix-loop touchpoints found in discovery (below). No hook, settings, security or schema file is involved.

Honest enforcement label: the script and its tests are **code-enforced** (behavioral tests run the CLI on real outputs). Every prompt change is **prompt-enforced**: an agent can still skip the call or ignore the verdict, and nothing blocks an Edit after a `non_product` verdict. Docs and CHANGELOG must say so. A hook that blocks edits after a non-product verdict is out of scope (settings/hook registration is owner-only, CLAUDE.md "Session setup gotcha").

Prior searches (mandatory, run by the main session; output in `/Users/omarmokhtar/IdeaProjects/claudekit/.claude/plans/phase0-chaosengine-2026-12-13.txt`, section `=== failure classify environment flake`, lines 156-180): `review-record.py rejections search "failure classify environment flake"` returned 7 rejection matches (6 are brief-only, no transcript). The one detailed hit, `retro2-classify` (REVISE 75), is about a stale heldout MANIFEST `plan_sha256` and a duplicated `SESSION_ID_SHAPE` literal: unrelated to failure classification, not a validated match for this design. `knowledge-ledger.py search` returned 2 ledger matches, both open reflections in `claudekit-ce-p11-test-depth` (`reflection-69ea5048d47c`: tests written from remembered APIs after compaction; the other entry, `reflection-f25d917a5b0b`, is truncated in the output); matched only on the word "failure", no root cause or fix recorded. Neither prior is a validated match, so neither changes this design. The related lesson in the first reflection (do not write tests from memory of CLI behavior) is why Step 1 captures real outputs. The section header at line 284 of the same file (`=== failure classifier environment flake fix loop`) is the `ck decide match` query; it printed no rule (see next section).

## Agreed rules checked

`ck decide match` was run by the main session with the query "failure classifier environment flake fix loop" (same phase0 file, `##### ck decide match` entry at line 284): **no rule matched**. Global rules in the briefing: G-040 (new-project scaffolding), G-041/G-042 (Allure, HTML mocks), G-034 (games tests), G-036 (parallel independent work): none touch this change (existing repo, no UI, no games, no Allure), so the plan touches none of them. G-040 file-size habit still applied: script under 300 lines, each test file under 200 lines.

Tier check (verified in `.claude/hooks/plan-lib.sh:21-46`, `pg_is_t3`): neither this worktree nor `/Users/omarmokhtar/IdeaProjects/claudekit` has `.claude/plan-gate.globs`, so the DEFAULT rule applies: any path under `.claude/*` is NOT Tier 3 (line 42), and `*.md` is NOT Tier 3 (line 43); everything else is. Therefore plan-gate does not treat the agent, command or skill prompts as Tier 3, nor `failure-classify.py` (under `.claude/operations/`), the fixtures `.md`, or the CHANGELOGs. The only Tier-3 paths in `Files:` are `tests/test_failure_classify.py` and `tests/test_failure_classify_wiring.py`; they need this plan approved and recorded before Step 1/3/9 edit them. Tier 2 stands. The prompts are still listed in `Files:` because the plan contract binds every written path.

## Discovery: where the fix loops are (all read this run)

| Touchpoint | Where the loop lives | Today's behavior |
|---|---|---|
| `build-error-resolver` agent | `.claude/agents/build-error-resolver.md:68-102` Phases 1-4, 7-iteration cap at :100, escalation at :120-126 | Assumes every build failure is a code error. Line 62 even tells it to "install package" for `ModuleNotFoundError`. Tools include Edit and Bash (:9). |
| `/build-fix` command | `.claude/commands/build-fix.md:55-82` runs the build and counts errors; loop at :101-114; status enum `CLEAN | PARTIAL | ESCALATE` at :125 | Captures `/tmp/build-errors.txt` and iterates on it; no cause check. |
| `autonomous-loop` skill | `.claude/skills/autonomous-loop/SKILL.md:22-37` exit conditions, :57-66 circuit breaker (already halts on "same error in 3 consecutive iterations") | Burns 3 iterations on an environment failure before halting. |
| `loop-operator` agent | `.claude/agents/loop-operator.md:29-41` stagnation table, :112-124 pause report | Detects stagnation shape only, never cause. |
| `/loop-start` command | `.claude/commands/loop-start.md:62-85` operator brief (runs between iterations in the orchestrating context, :64-68) | Same as above. |
| `systematic-debugging` skill | `.claude/skills/systematic-debugging/SKILL.md:39-75` Phase 1 already asks "Is it environment-specific?" (:59) but has no concrete check | Guidance only. Skill is `context: fork`, `allowed-tools: Read, Grep, Glob, Bash` (:4-6), so it can run the script. |

Not touched, with reasons: `.claude/hooks/post-implement.sh:125-138` runs `test_cmd` and prints `tail -60` on failure (a shell hook, bash 3.2, reviewed separately; adding a label there is a possible follow-up, see Open decisions). `.claude/agents/tester.md:63` already says to report flaky/env-dependent tests; unchanged. No ops script parses test output (grep of `.claude/operations/scripts/*.py` found none; `src/claudekit/cli/main.py:737` only checks three scripts exist, so no doctor change).

## Classifier design (the contract Step 2 implements)

File: `.claude/operations/scripts/failure-classify.py`. Python 3.9, stdlib only, under 300 lines, pattern table as module-level data (no mutable module state beyond constants).

CLI:
- `failure-classify.py [--file PATH] [--status N] [--exit-code]`; reads stdin when no `--file`. Reads at most the last 200 KB; lines truncated to 2000 chars before matching (regexes are simple, anchored on literal tokens, no nested quantifiers: ReDoS-safe).
- Prints one JSON object: `{"class": "product|non_product|unknown", "category": "...", "action": "fix|escalate|rerun-once|diagnose", "confidence": "high|low", "evidence": ["<matched line, <=160 chars>", ...], "also_non_product": ["<category>", ...]}`.
- Exit 0 always on a verdict (including unknown); `--exit-code` makes `non_product` exit 3 so shell callers can branch; exit 2 on usage/IO error (unreadable `--file`). Empty input and garbage input return `unknown` exit 0. A crash is treated by callers as `unknown` (fail open to today's behavior, never fail to "non-product").

Verdict rules (order matters):
1. `--status` hints, only when no text pattern matches: 127 -> `non_product/missing_binary`; 126 -> `non_product/permission`; 124 -> `non_product/timeout` (low); 137 -> `non_product/resource` (low, likely OOM kill).
2. Collect product hits and non-product hits line by line.
3. Product hits (strong code-defect diagnostics): `AssertionError`, pytest `E   assert`, `Expected:`/`Received:`, tsc `TS\d{4}`, rustc `error[E\d{4}]`, go `undefined: `, `imported and not used`, `SyntaxError`, `NameError`, `TypeError`, `AttributeError`, `ReferenceError`, mypy `: error: ... [code]`, ruff/eslint `path:line:col: CODE`.
4. Any product hit wins -> `class: product`, `action: fix`; any non-product categories seen are listed in `also_non_product` so the agent fixes only product-attributed failures and reports the rest. Rationale: the cost of a false non-product verdict (a real bug hidden behind a noisy log line such as a retry warning) is higher than the cost of one wasted fix iteration, which the existing 7-iteration cap and circuit breaker already bound.
5. Else non-product hits -> `class: non_product`, `action: escalate`, except `timeout` and `flake` (low confidence) -> `action: rerun-once` (rerun once; reclassify; if it fails again identically, escalate).
6. Else `unknown`, `action: diagnose`. Deliberately here: `ModuleNotFoundError`, `ImportError`, `Cannot find module` (category `import`): the module may be project code (product) or a missing third-party package (environment). The agent checks whether the module lives in the project tree; if it does not, it reports instead of `pip install`/`npm install`. Also `make: *** Error`, bare `FAILED` with no cause.

Non-product pattern table (category -> tokens): `missing_binary`: `command not found`, `spawn \S+ ENOENT`, `executable file not found in $PATH`, `is not recognized as an internal or external command`, `linker .* not found`. `network`: `ECONNREFUSED`, `ECONNRESET`, `ENOTFOUND`, `EAI_AGAIN`, `Temporary failure in name resolution`, `Could not resolve host`, `Network is unreachable`, `Connection refused`, `Failed to establish a new connection`, `CERTIFICATE_VERIFY_FAILED`, `npm ERR! network`. `permission`: `EACCES`, `EPERM`, `PermissionError`, `Permission denied`, `Operation not permitted`. `port_in_use`: `EADDRINUSE`, `Address already in use`, `address already in use`. `timeout` (low): `ETIMEDOUT`, `Command timed out`, `TimeoutExpired`, `Timeout of \d+ms exceeded`. `resource`: `ENOSPC`, `No space left on device`, `EMFILE`, `Too many open files`, `heap out of memory`, `Cannot allocate memory`. `toolchain`: `The engine ".+" is incompatible`, `Cannot connect to the Docker daemon`, `xcode-select: error`, `index.lock`, `rate limit`. `flake` (low): `RERUN`, `passed on retry`, `flaky`.

## Implementation steps

Order: fixtures and tests first (they define the table), then the script, then prompts, then docs.

### Step 1: Real sample outputs

- File: `tests/fixtures/failure_samples.md` (new; one file instead of ~20 so `Files:` stays exact)
- Action: create. Format: blocks `=== <id> | expect=<class>/<category> | status=<n or -> | source=captured|verbatim ===` followed by the raw output, ending at the next `===` header.
- Details: the implementer captures (`source=captured`) outputs by actually running commands in a temp dir (scratchpad), not by retyping: `bash -c nonexistent-tool-xyz` (127), a Python socket bind to an occupied port, `chmod 000` then open, a urllib call to a closed local port, `python -m pytest` on a one-line failing assert, on a test importing a missing project module, `python -c 'def f('` (SyntaxError), `mypy` on a one-line type error if mypy is installed (else verbatim), `timeout 1 sleep 5` (124). Where capture is impractical, use verbatim tool output from the tool's own docs/known format and mark `source=verbatim`: node `Error: spawn eslint ENOENT`, node `listen EADDRINUSE: address already in use :::3000`, go `exec: "gcc": executable file not found in $PATH`, npm `ENOTFOUND registry.npmjs.org`, yarn `The engine "node" is incompatible with this module`, `OSError: [Errno 28] No space left on device`, docker `Cannot connect to the Docker daemon`, tsc `error TS2345`, rustc `error[E0308]`, go `undefined: foo`, pytest-rerunfailures `RERUN`, and two toolchain samples that currently have no row coverage: `rate limit` (id `toolchain-rate-limit`, expect=non_product/toolchain, source=verbatim: `gh: API rate limit exceeded for user ID 1. (HTTP 403)`; a second candidate if capture is possible: `npm ERR! 429 Too Many Requests ... rate limit`) and `index.lock` (id `toolchain-index-lock`, expect=non_product/toolchain, source=captured if feasible: in a temp `git init`, `touch .git/index.lock` then `git add x` prints `fatal: Unable to create '<tmp>/.git/index.lock': File exists.`; scrub the tmp path to `/home/user/proj`). Test 1 parametrization covers them automatically, so every row of the toolchain category (`engine`, `docker`, `xcode`, `index.lock`, `rate limit`) has at least one sample.
- Required cases (minimum 20): one per non-product category (>=10 covering missing_binary x3, network x2, permission, port_in_use x2, timeout, resource, toolchain x4, flake); product x7 (pytest assertion, tsc, rustc, go build, mypy, SyntaxError, mixed); unknown x3 (`ModuleNotFoundError: No module named 'app.missing'`, `Cannot find module './x'`, `make: *** [all] Error 2`); adversarial x2: (a) pytest failure whose AssertionError text contains "Permission denied" must be `product`; (b) assertion failure plus an `ECONNREFUSED` log line must be `product` with `also_non_product: ["network"]`.
- Done when: file parses with the test loader of Step 3; every block has a header with all four fields; no secrets/paths of the owner (scrub home dir to `/home/user`) (~15 min).

### Step 2: The classifier script

- File: `.claude/operations/scripts/failure-classify.py` (new)
- Action: implement the contract above: table-driven (tuple list `(category, class_hint, confidence, compiled_regex)`), `classify(text, status)` pure function, `main(argv)` wrapper, `if __name__ == "__main__": sys.exit(main())`. Match `session_digest.py` style (shebang, module docstring stating advisory-not-blocking, `from typing import ...` for py3.9).
- Done when: `python3 .claude/operations/scripts/failure-classify.py --file <sample>` prints valid JSON; `ruff check .claude/operations/scripts/failure-classify.py` and `mypy` clean; file under 300 lines (~25 min).

### Step 3: Behavioral tests

- File: `tests/test_failure_classify.py` (new, under 200 lines; helper `run_classify(text, *args)` runs the script via `subprocess` like `tests/test_learn_verify.py:30-33`, with a `parse_samples()` loader).
- Tests: (1) parametrized over every sample block: class and category equal the header expectation (behavior on real output). (2) `test_no_product_sample_is_ever_non_product`: separate named safety test over all `product` and adversarial blocks (the false-negative guard that matters most). (3) mixed sample: `class=product` and `also_non_product` lists `network`. (4) `--status 127` with empty text -> `non_product/missing_binary`; `--status 1` empty -> `unknown`; `--status 124` -> `rerun-once`. (5) `--exit-code`: rc 3 on `non_product`, 0 on product and unknown. (6) fail-soft: empty stdin, 1 MB random bytes (within a time bound, `timeout=10`) -> `unknown`, rc 0; missing `--file` -> rc 2. (7) action mapping: timeout and flake -> `rerun-once`, other non-product -> `escalate`, product -> `fix`. The docstring names the mutation proof; the implementer EXECUTES it in Step 3.5 (below), it is not just documented.
- Done when: `python3 -m pytest tests/test_failure_classify.py -q` green (~25 min).

### Step 3.5: Mutation proof (executed by the implementer, then reverted)

- File: none written (a temporary edit to `.claude/operations/scripts/failure-classify.py`, reverted in the same step; the file is already in `Files:`).
- Action, in order, each with pasted output in the implementer's report:
  1. Baseline: `python3 -m pytest tests/test_failure_classify.py -q` green. Save a copy: `cp .claude/operations/scripts/failure-classify.py $SCRATCH/failure-classify.orig.py` (scratchpad, not `/tmp`).
  2. Mutation A: delete the `EADDRINUSE`/`Address already in use` row(s) from the pattern table. Run the test file. It MUST go red, with the port_in_use sample ids in the failure list. Paste the red `pytest` summary lines (the `FAILED` ids and the `N failed` line). Restore the file from the copy (`cp` back) and confirm green again.
  3. Mutation B: delete the `AssertionError` row (and the pytest `E   assert` row, since either alone would keep the pytest samples product) from the product patterns. Run. It MUST go red, including `test_no_product_sample_is_ever_non_product` and the adversarial "Permission denied inside an AssertionError" sample. Paste the red output. Restore and confirm green.
  4. If either mutation stays green, the tests are too weak: add the missing sample or assertion in Step 1/3 before continuing; do not proceed with a green mutation.
  5. Final check: `diff $SCRATCH/failure-classify.orig.py .claude/operations/scripts/failure-classify.py` prints nothing (the revert is exact); the mutated file is never committed.
- Done when: two pasted red outputs (A and B), two pasted green re-runs, empty diff (~10 min).

### Step 4: build-error-resolver (prompt-enforced)

- File: `.claude/agents/build-error-resolver.md`
- Changes: (a) Phase 1 (:70-77): insert a step 0 "Classify before editing": save the captured build output, run `python3 .claude/operations/scripts/failure-classify.py --file <out> [--status <rc>]`; `non_product` -> make NO edit, emit the new report block `NON-PRODUCT FAILURE` (category, evidence lines, suggested human/environment action, `BUILD STATUS: BLOCKED (environment)`); `rerun-once` -> rerun once then reclassify; `unknown` with category `import` -> check the module lives in the project tree before touching imports; `product` -> continue. When `also_non_product` is non-empty fix only the product errors and list the rest under "Remaining errors". (b) Phase 4 (:96-102): re-classify every iteration's output; a loop that turns non-product stops there. (c) Escalation criteria (:120-126): add "the classifier says non_product". (d) :62: reword the `ModuleNotFoundError` bullet to "fix import path; never pip/npm install to make a build pass: a missing third-party package is environment, report it".
- Anchors: the Anti-Patterns list is at :140-147; append the new NEVER line after :147. Frontmatter untouched (`tests/test_model_policy.py:122` pins `sonnet`).
- Done when: the file contains `failure-classify.py` and the `NON-PRODUCT FAILURE` block; the Anti-Patterns "NEVER" list gains "NEVER edit code for a non_product verdict"; `python3 -m pytest tests/test_model_policy.py -q` green (~15 min).

### Step 5: /build-fix (prompt-enforced)

- File: `.claude/commands/build-fix.md`
- Changes: after Step 3's capture (:80-81) add Step 3b: `python3 .claude/operations/scripts/failure-classify.py --file /tmp/build-errors.txt --exit-code`, with the build's exit status passed as `--status "$BUILD_RC"`. Where `${PIPESTATUS[0]}` goes: the existing `case` at :60-76 ends every arm with `<build cmd> 2>&1 | tee /tmp/build-errors.txt`, so `$?` would be `tee`'s status. Inside EACH of the five arms (typescript, eslint, go, rust, python), put `BUILD_RC=${PIPESTATUS[0]}` on the line immediately after the pipeline and before the `;;` (PIPESTATUS is reset by the next command, so nothing, not even `echo`, may sit between them). Step 3b then runs after `esac` and the `ERROR_COUNT` line, reading `$BUILD_RC`. Add a one-line note that this is bash-only (the snippet is a bash block; the alternative `set -o pipefail` is not used because it would change the error-count semantics); `rc=3` -> print `Status: ENVIRONMENT` report and stop before Step 4. Step 5 loop (:101-114): re-run the classifier on every re-run's output. Status enum at :125 gains `ENVIRONMENT`. Notes section (:150-156): "A non-product failure is reported, never patched around".
- Done when: `ENVIRONMENT` appears in the enum and Step 3b is between Step 3 and Step 4 (~10 min).

### Step 6: autonomous-loop (prompt-enforced)

- File: `.claude/skills/autonomous-loop/SKILL.md`
- Changes (keep to about 6 lines; the skill is context-budget gated): Exit-with-escalation list (:31-36) gains "5. The test or build failure is classified non-product (`failure-classify.py`)". Circuit Breaker list (:59-65) gains "- The failure classifier reports `non_product` (halt at once; do not spend the 3-iteration repeat budget; escalate with the evidence lines)". Phase 4 failures must be classified before Phase 3 re-runs.
- Existing tests that pin this file (read and verified this revision):
  - `tests/test_008_batch2_merges.py:30-52` `AUTONOMOUS_LOOP_UNION` (parametrized at :263-267, `fragment in _skill_text("autonomous-loop")`): the SKILL.md must keep every literal fragment, including `Do NOT use when:`, `Use when:`, `UserService.get`, `` `flake8 src/` ``, `` `max_iterations: 5` ``, `` `npm test` ``, `e.g`, `Convergence Criteria`, `Hard Convergence`, `Soft Convergence`, `Iteration Budget`, `Loop Design Patterns`, `Test-Fix Loop`, `Quality-Improve Loop`, `Search-Refine Loop`, `Safety Guards`, `Progress Validation`, `Idempotency Check`, `Destructive Operation Block`, `Loop State Tracking`, `Anti-Patterns` (the full list, :30-52). Also `test_the_loop_skill_has_exactly_one_iteration_budget` (:296-301): the body must still contain both `The cap that` and `unless the invoker raises it`. So the edit is ADD-ONLY: insert lines, never reword or remove an existing line in the Exit/Circuit Breaker/Iteration Budget sections.
  - `tests/test_skill_references.py:66-80` (`autonomous-loop` is in `WAVE_1`): `ck skill audit --json` must show `over_budget` false, limits `DEFAULT_MAX_LINES = 300` / `DEFAULT_MAX_TOKENS = 2000` (`src/claudekit/skill_fit.py:72-73`); current file has 82 non-blank lines, so lines are fine, tokens must be measured. Any `references/*.md` must stay linked from SKILL.md (:52-63): do not add or unlink references. Run `python3 -m claudekit.cli.main skill audit --json` (PYTHONPATH=src) before and after and compare `body_tokens` for `autonomous-loop`.
  - `tests/test_new_skills.py:15-28,31-63`: only existence, `---` frontmatter and `description:` in SKILL.md: keep the frontmatter untouched.
- Done when: both lists mention the classifier; `python3 -m pytest tests/test_008_batch2_merges.py tests/test_skill_references.py tests/test_new_skills.py -q` green; `python3 scripts/check-context-floor.py --check` still passes (~10 min).

### Step 7: loop-operator and /loop-start (prompt-enforced)

- Files: `.claude/agents/loop-operator.md`, `.claude/commands/loop-start.md`
- Changes: loop-operator stagnation table (:33-39) gains row "Iteration's failure output classifies non_product | 1 occurrence | Pause + report (Level 2), reason `non_product_failure`"; Phase 2 (:75-82) adds "run the classifier on the last iteration's captured failure output"; pause report `Pause reason` enum (:118) gains `non_product_failure`; the operator may run the script (read-only; `Bash` is in its tools, :9) but still never runs iterations itself. loop-start brief "Monitoring responsibilities" (:76-80) gains the same check; it runs in the orchestrating context between iterations (:64-68), so the honest mechanism line stays accurate.
- Frontmatter of `loop-operator.md` stays untouched (`tests/test_model_policy.py:122-124` pins its model). Edit anchors: stagnation table :29-41, Phase 2 :75-82, pause report :112-124; `loop-start.md` Monitoring responsibilities :76-80 inside the brief :62-85.
- Done when: both files name `failure-classify.py` and `non_product_failure`; `python3 -m pytest tests/test_model_policy.py -q` green (~10 min).

### Step 8: systematic-debugging (prompt-enforced)

- File: `.claude/skills/systematic-debugging/SKILL.md`
- Changes: Phase 1 "Gather Evidence" (:41-65) gains a step 0 "Classify the failure": run the script on the captured error; `non_product` ends the methodology at Phase 1 with a report (no hypothesis testing, no Phase 4 edit); add one line to the Evidence Collection Checklist (:69-73): "- [ ] Failure classified (product / non-product / unknown)".
- Done when: the skill names the script and the checklist line exists (~8 min).

### Step 9: Wiring test

- File: `tests/test_failure_classify_wiring.py` (new, under 80 lines)
- Tests, labelled in the docstring as reference-presence checks that do NOT prove an agent obeys them (prompt-enforced): each of the 6 prompt files from Steps 4-8 contains `failure-classify.py`; the referenced script path exists; every `--flag` the prompts use (`--file`, `--status`, `--exit-code`) is accepted by the script (run `--help` and assert). The build-fix snippet's `--exit-code` rc=3 contract is exercised end to end by running the script on a captured sample.
- Done when: `python3 -m pytest tests/test_failure_classify_wiring.py -q` green (~10 min).

### Step 10: CHANGELOG and maintainer notes

- Files: `CHANGELOG.md` (under `## [Unreleased]`, line 13, new subsection at the top), `.ai/CHANGELOG_AI.md` (one dated entry).
- CHANGELOG text: "### Failure classifier (P8) - New `failure-classify.py` ops script classifies failing build/test output as product, non-product (missing binary, network, permission, port in use, timeout, resource, toolchain, flake) or unknown. `build-error-resolver`, `/build-fix`, `autonomous-loop`, `loop-operator`, `/loop-start` and `systematic-debugging` now consult it before editing code and stop with an environment report on a non-product verdict. The script and its tests are enforced by the suite; the agent/command consultation is prompt-enforced (nothing blocks an edit after a non-product verdict). Unknown import errors are diagnosed, never auto-installed."
- Done when: entry present, no component counts hand-edited (hard rule 8) (~5 min).

## Testing strategy

Behavioral over structural (CLAUDE.md): the script is run as a subprocess on real captured outputs; the highest-value assertion is that no product output is ever labelled non-product. The wiring test is explicitly structural and is the only thing the suite can say about prompts. No hook is touched, so `ECC_HOOK_PROFILE` is not needed in these tests; set it anyway in the subprocess env to stay consistent with the repo's habit.

## Validation commands (run in the worktree)

```
python3 -m pytest tests/test_failure_classify.py tests/test_failure_classify_wiring.py -q
python3 -m pytest tests/ -q
ruff check src/ tests/ scripts/ .claude/operations/scripts/
mypy
python3 scripts/gen-docs.py --check
python3 scripts/gen-registry.py --check
python3 scripts/check-context-floor.py --check
python3 scripts/gen-plan-index.py --check
```

Which existing tests pin the six edited prompts (grepped and read in this revision):
- `tests/test_008_batch2_merges.py`: only `autonomous-loop` (Step 6): fragment union at :30-52 and the `The cap that` / `unless the invoker raises it` pair at :296-301. Edits must be add-only; the other five prompts are not named there.
- `tests/test_skill_references.py`: `autonomous-loop` is in `WAVE_1` (:29-36); the audit at :66-80 requires under 300 lines and 2000 body tokens, and `references/*.md` links intact (:52-63).
- `tests/test_new_skills.py`: `autonomous-loop` in `NEW_SKILLS` (:15-28): existence, frontmatter (`---`), `description:` only. `systematic-debugging` is not listed.
- `tests/test_model_policy.py:114-138` `SHIPPED_MODELS`: pins `build-error-resolver` and `loop-operator` frontmatter model to `sonnet`; edits touch bodies only, never frontmatter.
- No test names `build-fix`, `loop-start` or `systematic-debugging` in these four files. `tests/test_code_review_gate.py:131` caps `/code-review`, which this plan does not touch. The full suite in Validation still runs, as a backstop for other tests that scan all agent/command/skill files generically (not grepped individually: UNVERIFIED for generic scanners only, mitigated by the full-suite run).

## Rollback

All changes are additive prose plus three new files. `git revert` the commit, or delete `failure-classify.py`, the three test/fixture files and drop the added lines. Nothing writes state outside the repo; nothing is installed or registered.

## Risk assessment

- False non-product verdict hides a real bug (highest risk). Mitigation: product-wins precedence, `unknown` for ambiguous imports, only tight literal tokens, adversarial samples (assertion text containing "Permission denied"), and the dedicated no-false-negative test. Residual: a product bug that only emits environment-looking text (for example, a code path that itself raises `PermissionError` because of a wrong path) is classified non-product; the report always carries the evidence lines so a human can overrule, and `rerun-once` never applies to permission/missing_binary.
- False product verdict (an environment failure mixed with an unrelated assertion) wastes at most one iteration; bounded by the existing 7-iteration cap and circuit breaker.
- Prompt-enforced only: agents may skip the call. Not hook-enforced by design (owner-only files). State this in CHANGELOG; do not claim enforcement.
- Pattern drift: tool output formats change; the table is data and the samples file is the regression net. Samples marked `verbatim` were not captured on this machine and could be stale: recapture when seen.
- Blast radius: none of the six prompts is a god-node by this plan's knowledge (`project-graph.py hubs` not run: UNVERIFIED). Context floor may move by a few lines; Step 6 keeps `SKILL.md` additions to about 6 lines.
- Prior searches, `ck decide match` and the plan-gate tier rule are now verified (see Phase 0 and Agreed rules). Tests pinning the edited prompts are enumerated above. Still unverified (implementer checks in-step): whether `tests/fixtures/` already exists as a directory (`mkdir -p` if not), whether `mypy` is installed for the Step 1 capture (fall back to `source=verbatim`), generic all-prompt scanner tests (caught by the full-suite run), and `autonomous-loop` `body_tokens` headroom against 2000 (measured before/after in Step 6).

## Open decisions for the owner

1. Add a classification label to `.claude/hooks/post-implement.sh:132-136` (shell hook, would let `/code-review` stop on environment reds with a clear reason)? Default in this plan: no, follow-up.
2. A hook that blocks Edit after a non_product verdict (would make this code-enforced)? Default: no (owner-only hook/settings edits).
3. Should `unknown/import` default to "report, do not install" (as written) or allow the resolver to install a clearly third-party dev dependency? Default: report only.

## Code quality

Pure function plus thin CLI; pattern table is data; one helper per repeated check (`run_classify` in tests); no module-level mutable state; script under 300 lines, tests under 200 lines each (G-040 habit). Conventional commits, one concern per commit: `feat(ops): failure-classify script + samples + tests`, then `feat(agents): consult failure classifier in fix loops`, then `docs(changelog): P8 failure classifier`.
