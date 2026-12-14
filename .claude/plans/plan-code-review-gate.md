# Plan: deterministic gate before `/code-review` spawns the reviewer

Status: ready for review. Next step: Step 1 (edit `post-implement.sh`).
Tier: 3 (one step edits a hook script that executes configured shell commands; if the owner drops Step 1 the plan is Tier 2)

Files:
- .claude/hooks/post-implement.sh
- .claude/commands/code-review.md
- .claude/hooks/README.md
- tests/test_code_review_gate.py (NEW)
- CHANGELOG.md
- .ai/SESSION_STATE.md
- .ai/CHANGELOG_AI.md
- .claude/plans/plan-code-review-gate.md

## Agreed rules checked
`ck decide match` was not run (this planner has no Bash). The global rules injected into the brief were read: G-027/G-028 (this plan goes to a plan review before building; yes), G-029 (no topic or board; not touched), G-034 (games tests; not touched), G-036 (steps below are sequential on one file set; not touched). Implementer: run `ck decide match` on the Files list before editing.

## Phase 0 design precheck
Model: a project declares its own gate once, in `.claude/hooks/config.json` `project.{build,test,lint,coverage}_cmd` (`install.sh` detects them at install, `ck adapt` refreshes them; empty = "no such step"). `post-implement.sh` is the one existing runner that reads those keys, screens each command through `CommandValidator`, refuses a symlinked config, and exits 0/1. The value of this change sits in that script plus the 139-line command file; both are in `Files:`. Nothing new is invented: no new runner, no new config key.

Three gaps found while reading, each with a fix in this plan:
1. `post-implement.sh` never runs `lint_cmd` (it runs build, tests, coverage). The request asks for lint, so Step 1 adds `run_lint` using the same helpers.
2. `code-review.md` is at its ck-lint baseline: `.claude/lint-baseline.json` has `"code-review.md": 139` and `tests/test_rejection_briefs.py:1040` caps it at 140. The gate must be line-neutral. `/implement` forbids `--update-baseline`, so Step 2 trims prose to pay for the new block.
3. Step 1 parsing (`code-review.md:44`) builds `TARGET` with `sed 's/--severity\s\+\S\+//'`. `\s` is GNU-only and does not work in macOS BSD sed, and a new `--skip-gate` flag would leak into `TARGET`. Step 2 rewrites that one line with `[[:space:]]`.

## Type-check and discovery (Stop-and-ask answered)
- The kit has no separate type-check key. `COMMAND_KEYS` in `src/claudekit/adapt.py:78` is build/test/lint/coverage. Type-checking is covered only if the project folds it into `build_cmd` or `lint_cmd`. The plan does not invent a fifth key.
- The kit has no auto-discovery beyond `config.json` (`install.sh:642-647`, `adapt.py:557-573`). If a project left all commands empty the gate runs nothing. It prints the existing "No ... command configured. Skipping" lines and the review proceeds, visibly. Smallest option; no guessing. (`.claude/skills/verification-before-completion/references/runbook.md` has a marker-file detection list, but that is prose for an agent, not a runner; not used.)

## Flag decision
`--skip-gate` is supported by an existing pattern: `ship.md:4,226` (`--skip-tests`, warn when used) and `review.md:20` (`--no-panel`). The universal `command-flags` skill defines no skip flag, so this is a command-local flag like those two. A skipped gate is announced, never silent.

## Steps

### Step 1: add `run_lint` to the existing runner
File: `.claude/hooks/post-implement.sh` (226 lines; read with `offset/limit<=200`)
Action: edit
Details:
- After `run_tests` (ends at line 139) add `run_lint()` modelled on `run_tests` (lines 109-139): `get_project_config "lint_cmd"`, empty -> echo "No lint command configured. Skipping lint step." and `return 0`; otherwise `screen_cmd lint_cmd "$lint_cmd" || return 1`, run via `bash -c`, on failure echo `Lint: FAILED` then `tail -60` (60, not 20: `tests/test_hook_live_findings.py:167-179` requires `>=60` on failure paths and `>=5` failure sites, `<=20` on success tails).
- In `main()` (line 178): add `lint_ok=0`, run it between tests and coverage, add a `Lint:` line to SUMMARY, and make the pass condition (line 215) `build_ok && tests_ok && lint_ok`. Coverage stays advisory.
- Do not change `screen_cmd`, `get_project_config`, or the symlink refusal.
Done when: `bash .claude/hooks/post-implement.sh` in a scratch project with `lint_cmd":"false"` exits 1 and prints `Lint:    FAIL`; with `true` exits 0.

### Step 2: insert the gate into `/code-review`, line-neutral
File: `.claude/commands/code-review.md`
Action: edit (final file must be `<= 139` lines: `wc -l`; the new block is about 14 lines, so about 14 lines are removed elsewhere)
Details (quote the lines before editing; they are line numbers at the base):
- Line 44 (`TARGET=$(echo "$ARGS" | sed 's/--severity\s\+\S\+//' | xargs)`): replace with `sed -E 's/--severity[[:space:]]+[^[:space:]]+//; s/--skip-gate//'` so the flag never reaches `TARGET`. Same line count. Also update the `argument-hint` (line 4) to `[<path>|--pr <N>] [--severity critical|high|all] [--skip-gate]`.
- New `### Step 2b: Gate (build, lint, tests) - runs BEFORE any reviewer`, placed after Step 2 and before Step 3. One bash fence, kept to the shape below, plus a 3-line prose rule:
  ```bash
  GATE_OUT=.claude/reports/last-review-gate.txt; mkdir -p "${GATE_OUT%/*}"
  if echo "$ARGUMENTS" | grep -q -- '--skip-gate'; then echo "GATE SKIPPED (--skip-gate): build/lint/tests NOT run"
  elif bash .claude/hooks/post-implement.sh >"$GATE_OUT" 2>&1; then echo "GATE PASS"; tail -8 "$GATE_OUT"
  else echo "GATE RED"; tail -60 "$GATE_OUT"; exit 1; fi
  ```
  Prose: "On GATE RED print `CODE REVIEW STOPPED - GATE RED` with that tail, then STOP: do not run Steps 3-5c, do not spawn `code-reviewer`, do not touch `last-code-review.txt` (Step 5c would record that stale file's verdict). Fix the build and rerun. On GATE SKIPPED or when the tail shows 'Skipping' lines, pass `Gate: skipped/unconfigured` into the Step 3 brief and the report header."
- Pay for the lines (choose, then measure `wc -l`): Step 2's find block (lines 52-60) to a single `find ... | head -30`; the five-dimension list (77-82) to one line pointing at `code-reviewer.md`; Step 4's block (84-90) to two lines; the `/code-review .` example and one redundant Notes bullet; add one example `/code-review src/ --skip-gate`. Before cutting the dimension list run `grep -rn "Correctness\|5 dimensions" tests/` (a prior scan of tests found no match, re-verify).
- Keep `review-record.py record-code-review`, `--only-non-approving`, `--session-id`, and the `### Step 5c` heading unchanged: `tests/test_rejection_briefs.py:617-645,1040-1053` pins them.
Done when: `wc -l` is `<= 139`; `ck lint` shows no new `code-review.md` finding; the structure assertions in Step 4 pass.

### Step 3: document the hook change
File: `.claude/hooks/README.md`
Action: edit. `grep -n "post-implement\|lint_cmd" .claude/hooks/README.md` and add "Runs `lint_cmd`" to the post-implement section (UNVERIFIED which of lines 75-112 belongs to it; edit only that section). Note that `/code-review` calls the script as its gate.
Done when: the README's post-implement step list matches `main()`.

### Step 4: tests (new file)
File: `tests/test_code_review_gate.py` (NEW), small, no helper module. Pattern: extract a fenced block from the command and run it, as `tests/test_hook_live_findings.py` does; set `ECC_HOOK_PROFILE` explicitly; `PYTHONPATH=<repo>/src` so `screen_cmd` finds the validator.
Fixture: tmp project with `.claude/hooks/post-implement.sh` copied from the repo and a written `config.json` whose `project` holds the four commands.
Behavioral cases (run the extracted Step 2b fence with `cwd=tmp`, `ARGUMENTS` in env):
1. `test_cmd=false` -> rc 1, stdout has `GATE RED` and `Tests:    FAIL`. (A red gate stops the review.)
2. only `lint_cmd=false` -> rc 1. (Proves Step 1 is wired; mutant: drop `lint_ok` from the pass condition -> red.)
3. build/test/lint all `true` -> rc 0, `GATE PASS`.
4. red `test_cmd` plus `ARGUMENTS="--skip-gate"` -> rc 0, `GATE SKIPPED`.
5. all four commands empty -> rc 0 and stdout contains `Skipping` (announced, not silent).
6. Run the Step 1 fence with `ARGUMENTS="src --skip-gate --severity high"` and assert stdout `Reviewing: src` (flag and severity never reach TARGET; fails on BSD sed with the old `\s`).
Structure cases: Step 2b heading index < `### Step 3` index; the text names `post-implement.sh` and says the reviewer is not spawned on RED; no second runner (assert no `pytest`, `npm`, `ruff` token in the new fence); `len(lines) <= 139`.
Honest limit: prose "do not spawn code-reviewer on RED" is pinned as text only; the rc/marker are executed, the model's obedience is not. The round-cap hook (`review-round-cap.py`) counts spawns, so a stopped run costs no round.
Mutation controls (apply each by hand, expect RED, restore): delete `exit 1` from the fence (case 1); remove `lint_ok` (case 2); move Step 2b after Step 3 (ordering); restore `\s\+` in line 44 (case 6).

### Step 5: changelog and maintainer state
Files: `CHANGELOG.md` (`[Unreleased]`, user-visible: "`/code-review` runs the project's build/lint/tests first and stops on red; `--skip-gate`; `post-implement.sh` now runs `lint_cmd`"), `.ai/SESSION_STATE.md`, `.ai/CHANGELOG_AI.md` (short entries; CLAUDE.md "Docs").
No count changes, so `gen-docs.py --check` stays green.

## Validation commands (targeted; full suite is the owner's one run)
```
python3 -m pytest tests/test_code_review_gate.py tests/test_hook_live_findings.py tests/test_rejection_briefs.py tests/test_doctor_gate.py tests/test_day_one_blockers.py -q 2>&1 | tail -20
ruff check tests/test_code_review_gate.py
shellcheck .claude/hooks/post-implement.sh
ck lint
python3 scripts/gen-docs.py --check
wc -l .claude/commands/code-review.md
```

## Rollback
`git revert` the commit. No state, schema, or settings change; `.claude/lint-baseline.json` is not touched (never `--update-baseline`).

## Risk Assessment
- Cost: the gate runs the project's full `test_cmd` on every `/code-review` (this repo: `pytest tests/ -q`). Mitigation: `--skip-gate`. Open question for the owner: gate on `lint_cmd` + `build_cmd` only and leave tests to `/verify`? Default here is the full `post-implement.sh` set, as requested.
- Behavior change: `post-implement.sh` now fails on lint. Its config entry is `blocking:false`, so no commit/tool path newly blocks; `/implement` Phase 3 sees one more line. Callers expecting build+tests only: grep found only tests, none parse SUMMARY (UNVERIFIED for external user scripts).
- Prior searches: `review-record.py rejections search` and `knowledge-ledger.py search` were NOT run (no Bash). UNVERIFIED; implementer runs `rejections search "code review gate lint baseline"` first. Silence is not evidence.
- Trimming code-review.md prose could drop text some test pins; mitigated by the grep in Step 2 and the targeted run.
- Blast radius: `post-implement.sh` is a counted hook (`tests/test_dispatch_payload.py:411`, `test_structure.py:234`); behavior only, no add or rename. `project-graph` not queried (no Bash).

## Code quality
No new files except one test. The gate is 4 lines of shell reusing an existing screened runner; `run_lint` copies the sibling function's shape (YAGNI over a refactor of three near-identical `run_*`; extracting a shared helper is a separate cleanup, noted not done). Models and the cost-tracker hook are untouched.

HANDOFF TO: reviewer. Check: (1) Files list vs Step 2's trims, (2) 139-line ceiling arithmetic, (3) whether adding lint to `post-implement.sh` is acceptable or the gate should be build+tests only.
