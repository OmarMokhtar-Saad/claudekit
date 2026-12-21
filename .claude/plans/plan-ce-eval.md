# Implementation Plan: ChaosEngine audit fixes, batch 5 (eval)

## Status / next step
- **Status:** in review
- **Next step:** Step 1, plan lines 44-61
- **Step map:** Step 1 (non-finite prereg numbers) 44-61; Step 2 (sample_size cap) 62-70; Step 3 (eval CLI flags) 71-86; Step 4 (changelog) 87-92; Step 5 (freshness test, red) 93-105; Step 6 (rebase, clean tree) 106-111; Step 7 (re-record, single command) 112-121; Step 8 (commit and clean-archive check) 122-127; Step 9 (verification) 128-133
- **Open owner decisions:** the 4 questions under "Open questions" at the end.

Tier: 2
Branch: `fix/ce-eval` in `/Users/omarmokhtar/IdeaProjects/claudekit-ce-eval`, cut from origin/main 510331b2.
Rows: D-D17, D-D16 (+D4, D15), D-D6/D7/D18, D-D5 (`claudekit/.claude/plans/audit-ce-additions-2026-12-15.md:24,25,46,77`; evidence `audit-ce-evidence/D/audit-D.md:72-90,236-250`, read in the owner's checkout, not copied).

Tier reasoning: 15 files (the repo rule makes more than 15 Tier 3), `scripts/` and `tests/` only, plus data files; no hook, security, installer or registry file. The spec rules get stricter, so there is a changelog fragment.

Files: `scripts/evalprereg.py`, `scripts/evalprereg_cli.py`, `scripts/evalprereg_eval.py`, `scripts/run-evals.py`, `evals/prereg/README.md`, `evals/cassettes/long-horizon-loop.json`, `evals/cassettes/multi-step-refactor.json`, `evals/cassettes/oracle-solution-check.json`, `evals/cassettes/planner-delivers-artifacts.json`, `evals/cassettes/reviewer-refutes-and-formats.json`, `evals/cassettes/verifier-ground-truth.json`, `tests/test_eval_prereg_bounds.py`, `tests/test_eval_cli_flags.py`, `tests/test_eval_cassettes_fresh.py`, `changelog.d/fix-ce-eval.md`

Not edited on purpose: `scripts/evalcassette.py` (the fingerprint stays as is), `scripts/evalgrade.py` (D6 is fixed once, up front, in `main()`), `.github/workflows/ci.yml` (batch 6 owns CI), `tests/test_eval_replay.py` (423 lines, already over the 200-line test limit).

## Agreed rules checked
G-041, G-042, G-034: not touched (no Java tests, no UI, no games). G-027: runs as the session goal. G-040: not a new project; new test files stay under 200 lines and keep no module-level mutable state. No active rule is contradicted. UNVERIFIED: `ck decide match` and the two Phase 0 prior searches (`review-record.py rejections search`, `knowledge-ledger.py search`) were not run: this planner session has no shell. Run them before Step 1.

## Phase 0: design precheck
Model assumed: a cassette is valid only while `fingerprint(defn)` (`scripts/evalcassette.py:120-123`) equals the stored one. The fingerprint folds in the agent prompt, its mapped skills, the whole `.claude/operations/scripts` tree (`evalcassette.py:108-109`), `model-policy.json`, the fixture tree, prompt, tools and setup files. D17's value sits in `evals/cassettes/*.json`, written by a paid command, not in a code file; the pytest guards it. The prereg and CLI fixes live in `scripts/`, which the fingerprint does NOT cover, so no code fix here changes a fingerprint and the re-record can happen once, last. The hazard is cross-batch (Open question 1).

## Overlap with local branch `evals/cassettes-v2`
The coordinator says `evals/cassettes-v2` was merged as #95 and is in origin/main, so there is no separate work to merge. I could not run git (no shell), so this is inferred from files, not computed:
- Every stored `fingerprint` in `claudekit-wt-evals/evals/cassettes/*.json` differs from this worktree's (for example planner-delivers-artifacts `12f318a5...` vs `4b979be4...`).
- Its `operations_scripts` digest (`508862ff...`) differs from main's stored one (`0ff624e0...`). The audit's `D/r3/bisect.sh` says main's stored digest equals the 031c72b9 (#149) tree and no later tree. So the branch's recording is an older tree: stale against origin/main by inference.
- Nothing to cherry-pick. To confirm by computation, run once in this worktree: `python3 -c "import sys,json;sys.path.insert(0,'scripts');import evaldefs,evalcassette as e;[print(d['id'],e.fingerprint(d)==json.load(open('/Users/omarmokhtar/IdeaProjects/claudekit-wt-evals/evals/cassettes/'+d['id']+'.json'))['fingerprint']) for d in evaldefs.load_definitions()]"` (all False expected).

## Overview
Make the eval harness's own checks strict where the audit found holes: prereg specs reject non-finite and absurd numbers, verify catches a NaN report value, CLI flag combinations that were silently wrong become usage errors (rc 2), and the six committed cassettes are re-recorded once with a free pytest that fails whenever they go stale again.

## Scope
- **In Scope:** D17, D16/D4/D15, D6/D7/D18, D5 as listed above.
- **Out of Scope:** narrowing the fingerprint to the scripts an eval can run (audit's optional idea); making CI replay a hard gate; D-D20 (atomic_io lock name, a different batch); the other evalprereg flags.

## Prerequisites
- Owner-approved spend of about $1.36 for Step 7, and the owner's `claude` credentials on the machine that runs it (the main session runs Step 7, not a subagent).
- Before Step 7, the other batches that touch the fingerprinted files (Open question 1) are merged. This is a HARD STOP at the top of Step 7, not an escape hatch.

## Implementation Steps

### Step 1: Reject non-finite prereg numbers (D-D16, D4, D15)
- **File:** `scripts/evalprereg.py`, `scripts/evalprereg_cli.py`, `scripts/evalprereg_eval.py`, `evals/prereg/README.md`, `tests/test_eval_prereg_bounds.py`
- **Action:** Modify the four existing files; Create the test file.
- **Current code (re-checked):** `evalprereg.py:45-46` `_is_number` accepts NaN and inf; used for `threshold` (`:72-73`) and `max_total_cost_usd` (`:102-104`, where `inf > 0` passes). `evalprereg_cli.py:47` `json.load(fh)` on the spec accepts bare `NaN`, `Infinity` and `1e999` (the float parser makes inf, `parse_constant` alone does not catch it). `evalprereg_eval.py:126-127` `abs(entry.get("value", 0.0) - value) > 1e-9` is False for NaN (D15). `evalprereg_eval.py:103-104` `diff_spec` NaN != NaN (the D16 follow-on).
- **Root cause:** finiteness is never checked at lock time, and verify's comparison is not NaN-safe.
- **Details:**
  - `evalprereg.py`: `_is_number` returns true only for int/float non-bool, and a float must pass `math.isfinite` (check `isfinite` on floats only: `math.isfinite(10**400)` raises OverflowError). Messages: `threshold: must be a finite number`, `max_total_cost_usd: must be a finite number > 0`. Add `load_spec(fh)` = `json.load(fh, parse_constant=_reject_constant, parse_float=_finite_float)`, both helpers raising `ValueError("non-finite number ...")`. `write_record` (`:154-158`): serialize first with `json.dumps(record, indent=2, sort_keys=True, allow_nan=False)`, then open with `"x"` and write, so a bad record never leaves an empty file behind.
  - Do NOT touch `canonical_hash` (`:108-110`). `allow_nan=False` there would make `check_record` raise on an already-locked NaN record, outside any try in `verify_report` and `_prereg_verify`, turning rc 3 flags into a traceback.
  - `evalprereg_cli.py:47`: `spec = evalprereg.load_spec(fh)`. The existing `except (ValueError, OSError)` (`:48`) prints it and returns 2. Leave report and record loading lenient (`:82`, `read_record`): a verify of an old or tampered file must report flags (rc 3), not refuse to load (rc 2).
  - `evalprereg_eval.py:126-127`: `not (abs(entry.get("value", 0.0) - value) <= 1e-9)`; a NaN on either side is now a `VERDICT_MISMATCH`.
  - `evals/prereg/README.md`: one line saying `threshold` and `max_total_cost_usd` must be finite.
- **Tests** (`tests/test_eval_prereg_bounds.py`; load `evalprereg.py` by path like `tests/test_eval_prereg.py:10-14`; helpers `_st`, `_record`, `_report` copied from `tests/test_eval_prereg.py:20-38`, `Lab` from `tests/prereg_helpers.py`):
  - `test_validate_spec_rejects_nan_and_infinite_thresholds_that_used_to_be_accepted` (NaN, inf, -inf, `max_total_cost_usd=inf`; a huge int threshold `10**400` must not raise OverflowError).
  - `test_prereg_lock_refuses_literal_NaN_Infinity_and_1e999_that_used_to_lock` (CLI via `Lab.run("--prereg-lock", path)`, spec text hand-written with bare `NaN`; rc 2, nothing under `lab.prereg`).
  - `test_verify_flags_a_NaN_report_value_that_used_to_pass_clean` (D15: set `block["models"]["opus"]["pass_pow_k"]["value"] = float("nan")`; `VERDICT_MISMATCH` in `verify_report(...)`; old result `[]`).
  - `test_verify_of_a_record_locked_with_NaN_before_the_fix_flags_without_crashing` (build the record through `build_record`, write it with plain `json.dump`, run `--prereg-verify`; rc 3, `SPEC_CHANGED threshold`, no `Traceback` in stderr).
- **Done when:** red first: `python3 -m pytest tests/test_eval_prereg_bounds.py -q` shows the first three failing before the source edits (the fourth passes before and after, it pins behaviour); green after. Then `python3 -m pytest tests/test_eval_prereg.py tests/test_eval_prereg_hardening.py tests/test_eval_prereg_flags.py tests/test_eval_prereg_run.py -q` passes. Commit: `fix(eval): reject non-finite numbers in prereg specs and verify NaN report values`.

### Step 2: Cap prereg sample_size (D-D5)
- **File:** `scripts/evalprereg.py`, `evals/prereg/README.md`, `tests/test_eval_prereg_bounds.py`
- **Action:** Modify; append tests.
- **Current code:** `evalprereg.py:74-77` accepts any int >= 1 (`1e30` as an int locks with rc 0).
- **Root cause:** only a lower bound.
- **Details:** module constant `MAX_SAMPLE_SIZE = 1000`; message `sample_size: must be an integer from 1 to 1000`; one README line (README mentions `sample_size` at line 9). Value is my pick (Open question 3).
- **Test:** `test_sample_size_above_the_cap_used_to_lock_without_limit` (1001 and `10**30` rejected; 1000 accepted; bool, float and 0 still rejected).
- **Done when:** red then green with `python3 -m pytest tests/test_eval_prereg_bounds.py -q -k sample_size`. Commit: `fix(eval): cap prereg sample_size at 1000`.

### Step 3: Eval CLI flags (D-D6, D-D7, D-D18)
- **File:** `scripts/run-evals.py`, `tests/test_eval_cli_flags.py`
- **Action:** Modify; Create.
- **Current code (re-checked):** `run-evals.py:137-138` `argv[argv.index("--only") + 1]` raises IndexError when `--only` is last (D7); `:189` same pattern for `--inject`. `:155-159` checks only `k_arg >= 1`; `pass_at_k` clamps (`evalgrade.py:22`) while `pass_pow_k` uses the raw k (`evalgrade.py:32`) (D6). `:187-198` the replay branch; stats are appended only on the live branch (`:218`) and `:280` always builds `{"evals": stats, ...}`, so `--replay --trials/--k` is silently ignored and `--replay --json` prints empty evals (D18). `PREREG_UNSUPPORTED` (`evalprereg_cli.py:27`) already refuses `--prereg --replay`.
- **Root cause:** each flag is parsed and checked ad hoc, in its own place.
- **Details (all in `main()`):**
  - D7: read `--only` (`:137-138`) and `--inject` (`:189`) through `_flag_value(argv, name, str, None)` in a try; on ValueError print `bad flag value: ...` to stderr and return 2.
  - D6: right after `k = k_arg if k_arg is not None else trials` (`:159`): if `k > trials`, stderr `--k (3) cannot exceed --trials (2)`, return 2. Reject, not clamp: a clamp would report a k the user did not ask for. `ck eval --k 5` alone now fails (trials defaults to 1).
  - D18: once `replay` is set (`:187`): `--trials`, `--k` or `--json` in argv with `--replay` -> stderr `--replay serves recorded responses and takes no --trials/--k/--json`, return 2. Refusing `--json` is smaller than inventing a replay JSON schema (Open question 4).
- **Tests** (`tests/test_eval_cli_flags.py`; subprocess on the script, copy `_run_cli` from `tests/test_run_evals_trials.py:69-71`; `--dry-run` for D6/D7 since it returns 0 today):
  - `test_only_as_last_argument_used_to_raise_IndexError_now_exits_2`
  - `test_inject_as_last_argument_used_to_raise_IndexError_now_exits_2`
  - `test_k_greater_than_trials_was_accepted_with_inconsistent_stats` (`--dry-run --trials 2 --k 3` rc 2; `--trials 4 --k 2 --dry-run` rc 0)
  - `test_replay_used_to_ignore_trials_k_and_emit_empty_json` (three cases, each rc 2 with the message)
- **Done when:** red before the edit (4 failures), green after: `python3 -m pytest tests/test_eval_cli_flags.py -q`; then `python3 -m pytest tests/test_run_evals_trials.py tests/test_eval_cli_forwarding.py tests/test_eval_replay.py tests/test_eval_prereg_flags.py -q`. Commit: `fix(eval): validate --only/--inject values, --k <= --trials, and refuse --replay with trials/k/json`.

### Step 4: Changelog fragment
- **File:** `changelog.d/fix-ce-eval.md`
- **Action:** Create.
- **Details:** format from `changelog.d/README.md`: `### Fixed`, then bullets: committed eval cassettes re-recorded and a pytest fails when they go stale; prereg specs reject NaN/Infinity thresholds and `sample_size` above 1000; `--k` above `--trials`, a trailing `--only`/`--inject`, and `--replay` with `--trials/--k/--json` now exit 2.
- **Done when:** `python3 scripts/build-changelog.py --check` passes. Commit: `docs(changelog): eval audit fixes`. This is committed before the record so the record is literally the last change.

### Step 5: Write the freshness test and see it red
- **File:** `tests/test_eval_cassettes_fresh.py`
- **Action:** Create (do not commit yet).
- **Current code:** `scripts/evalcassette.py:196-217` `load_cassette` refuses a stale cassette, but only when replay runs; `ci.yml:335-338` replay is `continue-on-error: true`; no test compares stored fingerprints (`tests/test_eval_replay.py:148-225` only mutates inputs on a scratch store).
- **Root cause:** nothing fails when `.claude/operations/scripts` (or another fingerprinted input) changes after a recording; c512f79e (#156) and 35619534 (#164) did exactly that.
- **Details:**
  - Compute fingerprints in a subprocess with `CK_EVAL_*` variables removed from the environment (other tests set `CK_EVAL_DEFS`/`CK_EVAL_CASSETTES`, and `evaldefs.py:12` and `evalcassette.py:29` read them at import): `python3 -c` snippet that inserts `ROOT/scripts` in `sys.path`, loads `evaldefs.load_definitions()` and prints `{id: {"fingerprint": ..., "surface": ...}}` using `evalcassette.fingerprint` and `prompt_surface`. No model call, no stub binary.
  - Expected ids come from `ROOT/evals/definitions/*.json` on disk; assert that set is non-empty and equals the stems of `ROOT/evals/cassettes/*.json` (no missing cassette, no orphan), so the test cannot pass vacuously. Cassettes are read by explicit path under `ROOT`.
  - Per id: `stored["fingerprint"] == computed`; the failure message names the changed keys of `surface` against `stored["prompt_surface"]` and the fix command `python3 scripts/run-evals.py --record`, and warns that an untracked file under `.claude/operations/scripts` also changes the digest.
  - Mark it `@pytest.mark.serial` (confirm the registration line with `grep -n serial tests/conftest.py` when implementing; CI runs it outside the xdist pass, `ci.yml:64-67, 98-101, 166-172`). Reason: `tests/test_eval_replay.py:169-174` rewrites the agent prompt, a skill and an operations script in place; with `-n auto --dist loadfile` a parallel worker would see the mutated tree.
  - Test name: `test_every_committed_cassette_matches_its_definitions_fingerprint`; docstring: "Old behaviour: all 6 cassettes were stale at 510331b2, replay exited 1 and nothing failed because the CI replay step is advisory."
- **Done when (red):** `python3 -m pytest tests/test_eval_cassettes_fresh.py -q` shows the stale failure naming `operations_scripts` for all six ids, at the stage before the record.

### Step 6: Rebase and require a clean fingerprinted tree
- **File:** none edited (`evals/cassettes/*.json` is the next step's output).
- **Action:** Verify.
- **Details:** `git fetch origin && git rebase origin/main` so the tree recorded is the final one; re-run Step 5's test (still red). Then require this to print nothing: `git status --porcelain --ignored -- .claude/operations/scripts evals/fixtures evals/definitions .claude/agents .claude/skills .claude/model-policy.json | grep -v __pycache__`. `--record` fingerprints the working tree, so an untracked or modified file under those paths would give a cassette that is green here and red in CI.
- **Done when:** both checks are as stated.

### Step 7: Re-record, once, last
- **Hard stop first:** `git fetch origin` and confirm each of these is in origin/main (`gh pr list --state merged --head <branch>` or `git branch -r --contains`): `fix/ce-install-doctor`, `fix/ce-validator-guards`, `fix/ce-stop-hooks`, `fix/ce-runtime-tasks`, `fix/ce-runtime-ops`, `fix/ce-test-hygiene`. If any is missing, stop and ask the owner; do not record.
- **File:** `evals/cassettes/long-horizon-loop.json`, `evals/cassettes/multi-step-refactor.json`, `evals/cassettes/oracle-solution-check.json`, `evals/cassettes/planner-delivers-artifacts.json`, `evals/cassettes/reviewer-refutes-and-formats.json`, `evals/cassettes/verifier-ground-truth.json`
- **Action:** Modify (written by the command).
- **Details:** free checks first: `python3 scripts/run-evals.py --dry-run && python3 scripts/run-evals.py --validate-oracle`. Then the single named command, run once:
  `python3 scripts/run-evals.py --record`
  It runs each of the 6 evals once (trials default 1; no `--only`) and rewrites the six files.
  - Cost: the stale cassettes' `total_cost_usd` sum to $1.3613 (0.5017 + 0.2859 + 0.0470 + 0.3255 + 0.1226 + 0.0786), inside the approved $1.36 to rounding. The definitions resolve to the same models as in those cassettes (planner and reviewer to `opus`, verifier and plan-implementer to `sonnet`, `.claude/model-policy.json:29-50`, cassette `prompt_surface.model`). Per-eval caps are 1.0, 1.0, 1.0, 1.5, 1.0, 1.0 ($6.5 ceiling, not the expectation).
  - If an eval's checks fail on the new recording, `run-evals.py:222-224` writes no cassette for that eval. Do not retry on your own: stop and ask the owner (a retry is a second spend). A single-eval retry is `python3 scripts/run-evals.py --record --only <id>`.
- **Done when:** `python3 scripts/run-evals.py --replay` exits 0 with 6/6 passed (free) and Step 5's test is green.

### Step 8: Commit and prove it on a clean copy
- **File:** `tests/test_eval_cassettes_fresh.py`, the six cassette files
- **Action:** Commit.
- **Details:** `git add tests/test_eval_cassettes_fresh.py evals/cassettes` and commit `test(eval): re-record the 6 cassettes and assert they match their fingerprints` (one commit so no commit is red). Then extract a clean copy: `git archive HEAD | tar -x -C <scratch dir>` and run `PYTHONPATH=src python3 -m pytest tests/test_eval_cassettes_fresh.py -q` there, to prove CI will see the same digests as the working tree.
- **Done when:** the clean-copy run is green.

### Step 9: Verification (one full suite, Pro, one at a time)
- **File:** none edited.
- **Action:** Verify.
- **Details:** `python3 -m pytest tests/ -q`; `ruff check src/ tests/ scripts/ .claude/operations/scripts/`; `mypy`; `python3 scripts/gen-docs.py --check`; `python3 scripts/gen-registry.py --check`; `python3 scripts/build-changelog.py --check`. Re-run the Step 1-3 probes from `audit-ce-evidence/D` against the branch and put the new output in the PR body.
- **Done when:** all pass.

## Testing Strategy
- Depth: Tier 2 -> behavioural tests per bug; each regression test's name or docstring states the old behaviour; red before the fix, green after (commands in each step).
- The freshness test is the guard for the one data row; it makes no API call.
- Mutation check for the freshness test (run in Step 8, after the record): `cp .claude/operations/scripts/review-record.py /tmp/ce-eval-rr.orig && echo '#' >> .claude/operations/scripts/review-record.py`, run `python3 -m pytest tests/test_eval_cassettes_fresh.py -q` (expect red), then `cp /tmp/ce-eval-rr.orig .claude/operations/scripts/review-record.py && git diff --exit-code -- .claude/operations/scripts` (prints nothing).

## Rollback Plan
Revert the commits in reverse order. For the cassettes alone: `git checkout 510331b2 -- evals/cassettes` returns the stale set (replay fails again, as at base). No schema, hook or registry change; already-locked prereg records still verify because strict loading applies only to new specs.

## Risk Assessment
- **Low Risk:** Steps 2 and 3 (constant and usage errors); grep found no test, doc, workflow or skill that passes `--k` above `--trials` or `--replay` with `--trials/--k/--json`.
- **Medium Risk:** a new recording may read differently and may cost somewhat more or less than the old; the checks decide, and a failed check stops the step (Step 7). The freshness test proves only that stored fingerprints match, not answer quality. Local-only red if an untracked file sits under a fingerprinted path (message says so; Step 6 checks).
- **High Risk:** cross-batch staleness (Open question 1): any later merge touching `.claude/operations/scripts/**`, the eval agents' `.md`, their mapped skills, `model-policy.json` or `evals/fixtures/**` turns this test red until a second $1.36 record.
- UNVERIFIED: git ancestry of `evals/cassettes-v2` (no shell here); Phase 0 prior searches and `ck decide match`.

## Code Quality
- `evalprereg.py` `load_spec` and `_is_number`: single responsibility each (strict parse; number check). `main()` in `run-evals.py` is already long and over the 50-line limit; the plan adds about 12 lines of flag checks inline, grandfathered. Required: put the checks in one small helper `_check_flag_combos(argv, trials, k_arg, replay)` returning an error string or None, called once from `main()`; `main()` gains only the call and the rc-2 exit.
- New cases are added by: a new validation line in `validate_spec`, not by editing the existing branches.
- New test files stay under 200 lines; one helper per repeated check.

## Open questions
1. Cross-batch staleness. The new test fails any PR that edits the fingerprinted inputs (batches 3, 4, 6 likely touch `.claude/operations/scripts/**`). Options: (a) merge batch 5 last, or rebase and record after the others land (my recommendation); (b) also narrow the fingerprint to the scripts an eval's `allowed_tools` can run, as the audit suggests (only 2 of the 6 evals grant Bash; changes `evalcassette.py`, owner call); (c) accept a re-record per such PR. If anything lands after Step 7, a second re-record is needed: about $1.36 more, needs approval.
2. Spend. Expected about $1.36 (same models, one trial each). It would be higher only for retries after a failed check or more trials; neither is planned. Stop and ask if it goes past it.
3. Is `MAX_SAMPLE_SIZE = 1000` the right ceiling?
4. D18 JSON: refuse `--replay --json` (planned) or emit per-eval replay results?

HANDOFF TO: reviewer
---
Plan File: /Users/omarmokhtar/IdeaProjects/claudekit-ce-eval/.claude/plans/plan-ce-eval.md
Complexity: Medium
Files Affected: 15
Steps: 9
Risk Level: Medium
