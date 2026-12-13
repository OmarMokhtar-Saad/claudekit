# Plan: CE-P7 test result integrity (7a now, 7b outlined)

Status: draft rev 2 (round-1 findings fixed), ready for re-review. Next step: Step 1 (tests first: helpers + classifier tests, red).
Tier: 2 for 7a (new stdlib scripts, skill prose, tests; no hook, no security surface). Note: plan-lib.sh:40-45 classifies new tests/*.py as Tier 3 by default, so Files binding and review apply to every new test file. 7b is Tier 3 and gets its own plan.
Branch: ce/p7-test-integrity (worktree claudekit-ce-p7-test-integrity)

Files: .claude/operations/scripts/outcome_parsers.py, .claude/operations/scripts/tri_state_outcome.py, .claude/operations/scripts/flake_triage.py, .claude/operations/scripts/quarantine_store.py, tests/helpers_outcome.py, tests/helpers_outcome_fixtures.py, tests/test_tri_state_outcome.py, tests/test_tri_state_parsers.py, tests/test_flake_triage.py, tests/test_quarantine_store.py, tests/test_quarantine_add.py, .claude/skills/verification-before-completion/SKILL.md, .claude/skills/defect-pinning/SKILL.md, .claude/skills/ci-cd-pipeline/SKILL.md, CHANGELOG.md, .ai/CHANGELOG_AI.md, .claude/plans/plan-ce-p7-test-integrity.md

(7b files, NOT written by this plan: .claude/hooks/pre-push.sh, .claude/hooks/reflection.py, .claude/hooks/reflection-gate.py, tests/test_reflection_gate.py, tests/test_doctor_gate.py. Owner-applied, see section 7b.)

## Ideas covered
- top2: tri-state outcome (pass / fail / unmeasured). Skip, no-run, empty suite, unparseable output, timeout never count as pass. [7a classifier; 7b wires it into pre-push]
- top7: block a "fixed" claim whose rerun used unchanged tests. [7b, hook edits, owner-applied]
- top14: flake triage: 3 isolated reruns, stable-failure vs flake verdict, quarantine record {owner, ticket, date}. [7a]

## Phase 0 design precheck
Ownership model: the test RESULT is owned by one pure function, `classify(exit_code, text)` in `tri_state_outcome.py`; every consumer (pre-push hook, flake triage, the reflection receipt in 7b, skills prose) asks it instead of reading an exit code. Value-carrying files: the classifier (new), `pre-push.sh:143-157` (where exit 0 becomes "Tests: PASSED" and `:270` where the summary says PASSED), and `reflection.py:1073-1081` (where a receipt's `proofOutcome` is accepted as free text). Only the first is covered by 7a; the other two are protected hook files, hence 7b. This is a design choice, not a defect: 7a ships a tested classifier and triage tool that are useful alone (skills call them), and 7b is the thin enforcement wiring.

Prior searches (Phase 0, recorded output in `/Users/omarmokhtar/IdeaProjects/claudekit/.claude/plans/phase0-chaosengine-2026-12-13.txt`; this plan session has no shell, so these are the recorded runs, not re-runs):
- `review-record.py rejections search` + `knowledge-ledger.py search` "test skip flake rerun" (`:130-155`): REJECTIONS 17, LEDGER 4. All matches are on the single word "test" (agent-memory-learning round 2 REVISE 81; ledger `reflection-69ea5048d47c` = tests written from remembered APIs after compaction). None concerns outcome integrity, flake triage or quarantine. Validated: no prior rejection of a tri-state classifier or flake register exists in the record. Different from those priors: this plan's tests assert behaviour against real captured runner output and name a mutant per test.
- Same pair for "failure classify environment flake" (`:156-180`): REJECTIONS 7 (retro2-classify REVISE 75: stale heldout manifest, SESSION_ID_SHAPE duplicate; matched on "classify"/"failure" only), LEDGER 2. Not about this change. It is P8's territory (see Risk).
- `ck decide match` "test skip flake rerun quarantine" (`:282-283`): only G-034 (games tests in Pro desktop app); not applicable to this repo (not games). Other rules checked below.
- `ck decide match` re-run by the main session for "tri-state unmeasured test outcome skipped tests", "flake quarantine rerun triage" and "test result integrity" (phase0 file `:291-297`): empty output, rc 0, for all three. Caveat: a known-rule query also returned empty in that run, so empty may mean the matcher returned nothing, not that no rule exists; the global rules list (G-001..G-043) was read by hand and none concerns test outcomes.
Miss = unknown, not safe: the word-level hits cannot prove absence; hence every classifier rule below has a named-mutant test.

Audit correction (verified by reading current files): audit row 90 (`audit-chaosengine-2026-12-13.md:33`) says "Unchanged-test rerun blocked while reflection checkpoint pending: GAP / none". That is stale. `reflection-gate.py:272-289` `is_unchanged_rerun` and `:394-398` already deny a test command whose target is in the active failure set while a checkpoint is pending, with test `tests/test_reflection_gate.py:161-176`. The real remaining gap is the receipt side: `reflection.py:1080` rejects only "pending/unknown/not run/tbd/n/a" proofOutcome text, so a receipt that says "tests pass" clears the checkpoint with no evidence that anything changed. 7b targets that.

## Overview and scope
In scope (7a): result-format parsers, classifier + CLI, flake-triage script (triage + quarantine add flow) + quarantine store, skill prose (3 skills), tests, changelogs.
Out of scope: any hook edit (7b); P8's files (failure-classify.py, build-error-resolver.md, build-fix.md, autonomous-loop, loop-operator, loop-start, systematic-debugging); run-evals.py (already has pass@k/pass^k/flaky at `scripts/run-evals.py:514-574`, audit rows 280/392 = HAVE).

## Current state (anchors, all re-read)
- `.claude/hooks/pre-push.sh:131-135`: no test_cmd -> prints "No test command configured. Skipping tests." and `return 0`.
- `.claude/hooks/pre-push.sh:143-146`: `if output=$(bash -c "$test_cmd" ...)` -> "Tests: PASSED" on exit 0 only, so an `npm test` that runs zero tests prints PASSED.
- `.claude/hooks/pre-push.sh:268-270`: summary "Pre-push validation: PASSED" even when tests were skipped. `tests/test_doctor_gate.py:530-537` pins the skip line, no "Tests: PASSED", rc 0: must keep passing.
- `.claude/hooks/reflection-gate.py:83-84` `_TEST_MARKERS`, `:272-289` `is_unchanged_rerun`, `:373-379` `handle_post_tool_use`.
- `.claude/hooks/reflection-gate.py:66` `sys.path.insert(0, str(Path(__file__).resolve().parent))`: the sibling-import pattern flake_triage.py copies (inserting its own directory).
- `tests/test_session_digest.py:30` (`DIGEST = REPO / ".claude" / "operations" / "scripts" / "session_digest.py"`), `:269-273` (`sys.path.insert(0, str(scripts))` / `sys.path.remove`): the pattern tests use to import an ops script. helpers_outcome.py gives one `load_script(name)` helper for it.
- `.claude/skills/verification-before-completion/SKILL.md:51,58,67,91` "check for skipped tests" in prose only.
- `.claude/skills/ci-cd-pipeline/SKILL.md:171` "Flaky tests are tracked and quarantined" (checklist line only); `.claude/skills/defect-pinning/SKILL.md:3,14` quarantine = pin of a confirmed defect, not a flake register.
- `scripts/run-evals.py:534` `is_flaky` is the only existing flake logic (eval trials, not test suites).
- `.gitignore:109-110` ignores only `.claude/knowledge/proposals/*.md`; `.gitignore:36-47` and `:114` concern reviews/hooks. Nothing ignores `.claude/knowledge/quarantine.jsonl`: it is a COMMITTED, tracked file (decision 3 default stays).
- `scripts/gen-docs.py` and `scripts/gen-registry.py` contain no reference to `operations/scripts` (grep), so new ops scripts do not move generated counts; the gates still run in Step 6 as the proof.

## Design 7a
### outcome_parsers.py (under 300 lines; pure, table-driven, no module state)
`PARSERS` is a tuple of `(name, fn)`; each `fn(lines) -> Optional[Counts]` where `Counts = (passed, failed, errors, skipped)`; `None` = this runner's summary is absent. How `passed` is computed, per runner (only the LAST summary line, or for cargo/go the sum over summary lines, is read; progress lines like `FAILED test_x` are never parsed):
- pytest: final line `[=]* <n> <word>, ... in <t>s [=]*` (also `-q` form without `=`). Tokens: `passed`->passed, `failed`->failed, `error|errors`->errors, `skipped`->skipped; `xfailed`, `xpassed`, `deselected`, `warnings` are ignored for `passed` (own reasons, never added). `no tests ran` -> Counts(0,0,0,0) so reason can name it.
- unittest: `Ran N test(s) in` + the next result line. `OK` -> passed=N. `OK (skipped=K)` -> passed=N-K, skipped=K. `OK (expected failures=E)` -> passed=N-E. `FAILED (failures=F, errors=R[, skipped=K])` -> failed=F, errors=R, passed=max(0,N-F-R-K). `NO TESTS RAN` -> (0,0,0,0).
- jest: line `Tests:  1 failed, 4 passed, 2 skipped, 1 todo, 8 total`; tokens passed/failed/skipped (`todo` ignored). vitest: `Tests  1 failed | 4 passed | 2 skipped (7)`. One regex handles both (`^\s*Tests:?\s+` then `(\d+) (failed|passed|skipped)` tokens); it does not match `Test Files` or `Test Suites` lines.
- go test: no per-test counts in plain output, so `passed` = number of package lines `ok <pkg> <time>` that do NOT end in `[no tests to run]`; `failed` = `--- FAIL:` lines if present (with -v) else package lines starting `FAIL`; `skipped` = `--- SKIP:` lines; with `-v`, `passed` = `--- PASS:` count instead. `?   <pkg> [no test files]` and `ok ... [no tests to run]` count nothing. The reason string says "go: passed counts packages" when -v is absent. A fully green `go test ./...` therefore has passed >= 1 and is `pass`; a run whose `-run` filter matched nothing is `unmeasured`.
- cargo: every `test result: <ok|FAILED>. P passed; F failed; I ignored; ...` line is summed (one per test binary and doctest run): passed=P, failed=F, skipped=I. `0 passed` everywhere -> `unmeasured`.
- Unknown runner / no recognised line -> `None` -> classifier sees Counts(0,0,0,0) with `summary_found=False`.

### tri_state_outcome.py (classify + CLI; under 300 lines)
`classify(exit_code: Optional[int], text: str) -> dict` returning `{"outcome": "pass"|"fail"|"unmeasured", "passed", "failed", "errors", "skipped", "reasons": [...]}`. Input prep `prepare(text)`: keep the LAST 200,000 chars, split into lines, truncate each line to 2000 chars BEFORE any regex (ReDoS-safe, anchored literal tokens, same discipline as P8). Rules, applied in this order (first match wins):
1. `fail` if failed + errors > 0, at any exit code (a wrapper that swallows rc must not hide red). This includes a pytest collection error (`1 error in 0.2s`, rc 1 or 2): decided `fail`, reason "errors>0 (collection or fixture error)": the suite is red and the test did not pass; for triage three such runs read as `stable-failure`, which is right (a test that cannot be collected is a defect).
2. `unmeasured` if exit_code is None (no exit code supplied, or the run timed out / failed to spawn) or exit_code < 0 (killed by signal), whatever the text says; reasons name which ("no exit code (timeout or spawn failure)", "killed by signal N"). A partial `5 passed` printed before a timeout can never be `pass`.
3. `unmeasured` if exit_code != 0 with failed == errors == 0. This covers both sub-cases and the reason names the one that applies: (a) passed == 0 or no summary: pytest rc 5 "no tests ran", rc 4 usage error "file or directory not found", jest "No tests found", garbage; (b) passed >= 1 but rc != 0: a non-test gate failed after the tests (coverage threshold `FAIL Required test coverage of 90% not reached` rc 1, plugin failure, crash or teardown abort after the summary). DECIDED `unmeasured`, not `fail` (no test is known to have failed) and not `pass` (the command did not succeed). Reason: "rc N with passed P and no failures: non-test gate failed (coverage threshold, plugin, teardown crash); check --cov-fail-under in pyproject addopts, or rerun with --no-cov".
4. `pass` iff exit_code == 0 AND passed >= 1 (failed == errors == 0 is guaranteed by rule 1). Skipped, xfailed, deselected and todo are reported in their own fields and never added to `passed`.
5. Otherwise `unmeasured` (rc 0 with passed == 0: all skipped, zero tests, no parseable summary, empty output).
CLI: `tri_state_outcome.py [--file P] [--exit-code N] [--require-passed N]`; stdin when no `--file`. `--exit-code` omitted means exit code UNKNOWN (None): output text alone can yield `fail` (rule 1) or `unmeasured` (rule 2), never `pass`. Prints the JSON; exit 0 pass / 1 fail / 2 unmeasured (also 2 for unreadable `--file`, with reason). `--require-passed N` downgrades `pass` to `unmeasured` when passed < N. rc values avoid 3, which P8's `failure-classify.py --exit-code` contract uses.

### flake_triage.py (triage + CLI; under 300 lines) and quarantine_store.py (under 300 lines)
Verdict source (round-1 fix): triage is stateless and persists nothing; `quarantine add` RUNS triage itself and records the verdict it just obtained. There is no `--verdict-from-run`, no verdict file.

`triage(argv_base, test_id, run, kind="generic", runs=3, seed="0", timeout=300.0, base_env=None, randomly=None) -> dict`:
- Validation first (raises `ValueError`, CLI maps to rc 2, `run` is never called): `test_id` non-empty, no control characters, must NOT start with `-` (it would be read as a runner option; go users pass a `-run` pattern like `^TestX$`, with `-run` ending `argv_base`); `runs >= 2`; `timeout > 0`; `argv_base` non-empty. argv is `argv_base + [test_id]`, a list, no shell (`shlex.split` on the CLI `--cmd`).
- Exact env passed to every run (a fresh copy per run; tests assert these dicts): `env = dict(base_env or os.environ)`; remove `PYTEST_ADDOPTS`; set `PYTHONHASHSEED = str(seed)`; when `kind == "pytest"` set `PYTEST_ADDOPTS = "-p no:cacheprovider"` plus `" -p no:randomly"` ONLY when pytest-randomly is present (`randomly` argument: True/False, or None -> `importlib.util.find_spec("pytest_randomly") is not None`; CLI `--randomly {auto,present,absent}`, default auto, because the probe runs in the triage interpreter and `--cmd` may use another venv). The user's own `PYTEST_ADDOPTS` is replaced, not extended, on purpose (it may carry ordering, `-x` or coverage options that change isolation); the replaced value is reported under `env_overrides` in the result. Other kinds: only `PYTHONHASHSEED` is set.
- `kind` default for the CLI: `pytest` when any token of `argv_base` has basename `pytest` (covers `pytest ...` and `python3 -m pytest ...`), else `generic`; `--kind` overrides.
- Runner contract: `run(argv, env, timeout) -> (exit_code: Optional[int], text: str)`. Default `default_run` uses `subprocess.run(..., capture_output=True, text=True, errors="replace", timeout=timeout)` and merges stdout+stderr; on `subprocess.TimeoutExpired` returns `(None, partial_output)`; on `OSError` returns `(None, str(err))`. Per-run timeout is therefore measured, not assumed: a timed-out run classifies `unmeasured` (rule 2) and the verdict is `unmeasured`.
- Each run is classified with `tri_state_outcome.classify`. Verdict: all runs `fail` -> `stable-failure` (product defect: go to defect-pinning); any run `unmeasured` -> `unmeasured` (checked before the pass/mixed cases, never guessed, never pass); otherwise (all pass, or a mix of pass and fail) -> `flake`. Result: `{"verdict", "test", "kind", "env_overrides", "runs": [{"outcome", "exit_code", "reasons"}]}`.
- CLI `triage --cmd "<argv_base>" --test ID [--kind K] [--runs N] [--seed S] [--timeout SEC] [--randomly M]` prints the JSON; exit 0 `flake` / 1 `stable-failure` / 2 `unmeasured` or usage error.

`quarantine_store.py` (pure functions; every path and the date are arguments; no module state):
- Row: `{"test", "owner", "ticket", "date": "YYYY-MM-DD", "verdict": "flake", "runs": [outcome, ...]}`, JSON lines, append-only, default path `.claude/knowledge/quarantine.jsonl` (cwd-relative, overridable with `--store`).
- `validate_entry(test, owner, ticket)`: owner non-empty after strip; ticket must be an `https://` URL with a host; test id passes the same rule as triage. Failure -> `ValueError`.
- `effective_rows(rows)`: ONE row per test id, the NEWEST (greatest `date`; same date -> later line wins). Re-adding a test id appends a new dated row, which renews it; older rows for that id are history and never reported or expired.
- `expired(row, today, max_age_days=30)`: `(today - date).days > 30` (30 days old is still valid, 31 is EXPIRED). Applies to effective rows only.
- `list_entries(path, today)`: prints one line per effective row, `EXPIRED` suffix where applicable; empty/missing file prints `no quarantine entries`, rc 0; rc 1 if any effective row is expired; malformed JSON lines are skipped with a count on stderr (`N malformed line(s) skipped`), never crash. `today` is a `datetime.date` argument (CLI `--today YYYY-MM-DD`, default `date.today()`), so expiry is tested without a clock.
- `flake_triage.py quarantine add --test ID --owner NAME --ticket URL --cmd "<argv_base>" [--kind --runs --seed --timeout --randomly --store --today]`: (1) `validate_entry` first (rc 2, file unchanged, the runner is NOT called); (2) run `triage`; (3) append the row only when the verdict is `flake`; verdict `stable-failure` or `unmeasured` -> rc 2, prints the verdict, file unchanged (a defect is pinned by defect-pinning, never hidden as a flake). `quarantine list [--store --today]` as above.
- `main(argv, *, run=default_run, today=None, randomly=None)`: thin, injectable, so CLI tests use fake runners and a fixed date.
- P8 relation (note, no redesign): P8's `failure-classify.py` returns `flake` with `action: rerun-once` (P8 plan line 54). flake_triage is the stronger version of that single rerun. 7a does not touch P8 files and does not import `failure-classify.py` (hyphenated name, not merged yet). After both merge, a one-line follow-up in the P8 prompts ("on flake, run flake_triage.py instead of one rerun") is a separate commit decided by the owner.

### Skills prose (prompt-enforced, say so honestly)
- `verification-before-completion/SKILL.md`: add a short "Tri-state result" block near Step 3/4 (`:44-58`): outcomes are pass/fail/unmeasured; skip, no-run, timeout or a non-zero exit with no failed test is unmeasured and is quoted as such in the claim; run `tri_state_outcome.py --exit-code N` on the test output; add the top7 rule "a claim that a failing test is now fixed must name what changed since the failing run (code diff) and show the same test now passing; a rerun with no change in between is flake evidence, not fix evidence" (enforced by hook only after 7b). ~8 lines; `check-context-floor.py --check` must stay green.
- `defect-pinning/SKILL.md`: one paragraph under "Quarantine so the gate stays green" (`:59`): a flake is not a defect pin; triage first with `flake_triage.py triage`; flake quarantines go through `flake_triage.py quarantine add` (owner + https ticket + date in `.claude/knowledge/quarantine.jsonl`, 30-day expiry, re-add renews).
- `ci-cd-pipeline/SKILL.md:171`: replace the checklist line with "Flaky tests are triaged (3 isolated reruns) and quarantined with owner, ticket and date (`flake_triage.py`)".

## Implementation steps (7a) - tests first, so no stub can satisfy a Done-when
### Step 1: test helpers and classifier tests (red)
- Files: `tests/helpers_outcome.py` (new: `load_script(name)`, `run_cli(script, text, *args)`, `FakeRun` recording calls and returning scripted `(exit_code, text)` results; no clock helper, `today` is an argument), `tests/helpers_outcome_fixtures.py` (new: frozen `Fixture(kind, name, rc, text, outcome, passed, skipped)` tuples, real captured output per runner), `tests/test_tri_state_outcome.py` (new), `tests/test_tri_state_parsers.py` (new). Each file under 200 lines (check `wc -l`).
- Done when: the four files exist and `python3 -m pytest tests/test_tri_state_outcome.py tests/test_tri_state_parsers.py -q` runs and FAILS only with ImportError / missing script (red state recorded).
### Step 2: parsers and classifier (green)
- Files: `.claude/operations/scripts/outcome_parsers.py`, `.claude/operations/scripts/tri_state_outcome.py` (new). Shebang + docstring in `session_digest.py` style, `from typing import ...` (py3.9).
- Done when (all required): the Step 1 tests are green; ruff + mypy clean; `wc -l` of each script < 300; mutation spot-check by the implementer: add `skipped` into `passed`, then drop the `exit_code is None` rule, then swallow the rc-nonzero-with-passed rule; each makes at least one named test fail; revert each. `python3 .claude/operations/scripts/tri_state_outcome.py --exit-code 0 < /dev/null` -> unmeasured JSON, exit 2 (smoke only, not the gate).
### Step 3: triage and quarantine tests (red)
- Files: `tests/test_flake_triage.py`, `tests/test_quarantine_store.py`, `tests/test_quarantine_add.py` (all new, each under 200 lines, using `helpers_outcome.py`).
- Done when: files exist; `pytest` on them fails only because the scripts are missing.
### Step 4: triage and quarantine implementation (green)
- Files: `.claude/operations/scripts/quarantine_store.py`, `.claude/operations/scripts/flake_triage.py` (new). `flake_triage.py` imports the classifier with `sys.path.insert(0, str(Path(__file__).resolve().parent))` (pattern at `reflection-gate.py:66`).
- Done when: Step 3 tests green; ruff + mypy clean; each script < 300 lines; mutation spot-check: make `triage` cache by test id, make an unmeasured run count as pass, make `expired` use `>=`; each fails a named test; revert. Real-subprocess tests in `test_flake_triage.py` (timeout, spawn error, merged stdout) are part of the green set.
### Step 5: skills prose
- Files: the three SKILL.md files above. Done when: each contains the script name; `python3 scripts/check-context-floor.py --check` and `python3 scripts/gen-docs.py --check` pass.
### Step 6: changelogs and gates
- Files: `CHANGELOG.md` `[Unreleased]`, `.ai/CHANGELOG_AI.md`. Run the full Commands list from CLAUDE.md. If a generator check fails, regenerate with the generator, never hand-edit counts (grep shows the generators do not reference `operations/scripts`, so none is expected).

## Testing strategy (behavioural; each test names the mutant it kills)
tests/test_tri_state_parsers.py: one parametrized matrix over `FIXTURES`, six runners (pytest, unittest, jest, vitest, go, cargo) x four fixtures each, real captured output, assert outcome + passed + skipped + rc:
- pass-with-skips (pytest "2 passed, 1 skipped in 0.1s"; unittest "Ran 3 tests ... OK (skipped=1)"; jest "Tests: 1 skipped, 2 passed, 3 total"; vitest "Tests  1 skipped | 2 passed (3)"; go -v with one `--- SKIP:`; cargo "2 passed; 0 failed; 1 ignored") -> `pass`, skipped reported. Kills: over-strict mutant treating any skip as unmeasured; mutant dropping the skip count.
- ALL-SKIPPED per runner (pytest "3 skipped in 0.1s" rc 0; unittest "Ran 3 tests ... OK (skipped=3)"; jest "Tests: 3 skipped, 3 total"; vitest "Tests  3 skipped (3)"; go "ok  pkg  0.01s [no tests to run]" and `-v` all `--- SKIP:`; cargo "0 passed; 0 failed; 3 ignored") -> `unmeasured`. Kills: a mutant counting skips as passed in ANY single runner's parser.
- failing fixture per runner -> `fail` with failed >= 1. Kills: parser that loses the failed count.
- no-tests fixture per runner (pytest rc 5 "no tests ran"; unittest "NO TESTS RAN"; jest "No tests found" rc 1; vitest "No test files found" rc 1; go "[no test files]"; cargo "0 passed" all binaries) -> `unmeasured`.
- jest vs vitest: separate cases so the shared regex cannot swallow the `Test Files` line (a fixture with `Test Files  1 passed (1)` and `Tests  1 failed | 2 passed (3)` -> `fail`). Kills: parser reading the wrong line.
tests/test_tri_state_outcome.py (rules, CLI, input handling):
- pytest rc 5 "no tests ran" -> `unmeasured`, not `fail`. Kills: any-nonzero->fail and ->pass mutants.
- pytest collection error "1 error in 0.2s" rc 2 and rc 1 -> `fail`, reason "errors>0". Kills: collection error read as unmeasured or pass.
- pytest usage error rc 4 "ERROR: file or directory not found" (no summary) -> `unmeasured`.
- coverage threshold: "5 passed in 1.0s" + "FAIL Required test coverage of 90% not reached" rc 1 -> `unmeasured`, reason names the non-test gate. Crash after summary: same text rc 139 -> `unmeasured`; rc -11 -> `unmeasured` "killed by signal". Kills: mutant mapping rc!=0 with passed>0 to pass or to fail.
- timeout partial output: `classify(None, "5 passed in 1.0s")` -> `unmeasured`; `classify(None, "1 failed, 4 passed in 1.0s")` -> `fail`. Kills: ignoring the missing exit code. Rule order pinned: a timed-out run (exit None) whose partial output shows "1 failed" is `fail` (rule 1 before rule 2), kept as planned; test `test_timeout_with_partial_failure_is_fail`.
- rc 0 but "1 failed, 4 passed" (wrapper swallowed rc) -> `fail`. Kills: trusting the exit code alone.
- empty output rc 0 and garbage rc 0 -> `unmeasured`. Kills: default-to-pass.
- `--require-passed 5` with 3 passed -> rc 2; with 5 passed -> rc 0. Kills: ignored threshold.
- CLI: stdin only with no `--exit-code` and "3 passed in 0.1s" -> rc 2 reason "no exit code"; same with `--exit-code 0` -> rc 0; `--file` of a failing log -> rc 1; `--exit-code 0 < /dev/null` -> rc 2; missing `--file` -> rc 2.
- Input handling: a 2,500-char line whose pass token sits after char 2000 ("x"*2500 + " 3 passed in 0.1s") -> `unmeasured` (kills: no per-line truncation); a 300,000-char filler with "3 passed in 0.1s" only as the FIRST line -> `unmeasured`, same text as the LAST line -> `pass` (kills: no tail window / wrong end kept); a 1 MB single line classifies in well under a second.
tests/test_flake_triage.py (fake runs, plus three real-subprocess tests):
- 3 fails -> `stable-failure`; 3 passes -> `flake`; fail/pass/fail -> `flake`. Kills: verdict inversion.
- one run unmeasured (fake returns `(0, "")`) -> `unmeasured`; one run `(None, "")` -> `unmeasured`; mix of fail and unmeasured -> `unmeasured`. Kills: unmeasured treated as pass or fail.
- `run` called exactly `runs` times; each call's argv == `argv_base + [test_id]`, each timeout == the argument, each env equals the exact dict: kind pytest with randomly present -> overrides `{"PYTHONHASHSEED": "0", "PYTEST_ADDOPTS": "-p no:cacheprovider -p no:randomly"}`; randomly absent -> `PYTEST_ADDOPTS == "-p no:cacheprovider"` (no `-p no:randomly`); kind generic -> only `PYTHONHASHSEED`; ambient `PYTEST_ADDOPTS="-x"` in `base_env` is absent from the env of kind generic runs and replaced for pytest. Kills: dropped seed, flag passed when plugin absent, leaked/appended user addopts, whole-suite argv.
- validation: test id `""`, `"-k"`, `"--maxfail=1"`, `"a\nb"` -> `ValueError`, `run` call count 0; `runs=1` -> `ValueError`; `timeout=0` -> `ValueError`. Kills: option injection through the test id.
- `kind` auto-detection: `["python3","-m","pytest","-q"]` -> pytest; `["go","test","-run"]` -> generic.
- independence (kills a cache or shared state keyed by test id or argv): call A = (argv `["pytest","-q"]`, id `t::a`, fake all-fail) -> `stable-failure`; call B = (argv `["npm","test","--"]`, id `t::b`, fake all-pass) -> `flake`; call A' = (SAME argv and id as A, a different fake that passes) -> `flake`, and call A'' with the original all-fail fake again -> `stable-failure`. Each result carries only its own runs and env.
- real-subprocess (default_run): `[sys.executable, "-c", "import time; time.sleep(5)"]`, `timeout=0.5`, runs=2 -> verdict `unmeasured`, reasons mention no exit code, wall time < 3 s (the timeout is measured, not assumed); `["/nonexistent-cmd-ck-p7"]` -> `unmeasured` (spawn error); `[sys.executable, "-c", "print('3 passed in 0.1s')", "x"]` x3 -> `flake` and `runs[0].exit_code == 0` (stdout is captured and parsed).
tests/test_quarantine_store.py (store + list, `today` injected):
- row dated 31 days before `today` -> `EXPIRED` and rc 1; 30 days -> valid, rc 0; 29 -> rc 0. Kills: off-by-one either way, missing expiry.
- dedup: same test id twice, old row 40 days ago and new row 5 days ago -> `list` prints ONE line for it, not expired, rc 0 (kills: expiring on the oldest or on any row); old row 5 days and new row 40 days -> EXPIRED (kills: "first row wins"); two rows same date -> the later line wins (verified by differing `owner`).
- empty and missing store -> prints `no quarantine entries`, rc 0; store with one valid and one malformed line -> valid one listed, stderr "1 malformed line(s) skipped", no crash.
- `validate_entry`: empty or whitespace owner, empty ticket, `http://x`, `https://` (no host), `ftp://x` -> `ValueError`.
tests/test_quarantine_add.py (CLI `main` with fake runs, fixed `today`, tmp store):
- owner missing / ticket missing / non-https ticket -> rc 2, store file unchanged (or absent), `run` call count 0. Kills: accepting anonymous quarantine; running the suite before validating.
- all-pass fake -> verdict flake -> rc 0, exactly one appended row with `test, owner, ticket, date == today.isoformat(), verdict "flake", runs`. Kills: no persistence, wrong date.
- all-fail fake -> `stable-failure` -> rc 2, store unchanged, stdout names the verdict. Kills: hiding real defects.
- one unmeasured run -> rc 2, store unchanged. Kills: unmeasured accepted as flake.
- add twice (second 3 days later) -> two rows, `list` shows one, dated the later day.
Honesty note: skill prose is prompt-enforced; no test proves an agent obeys it. A reference-presence test is NOT added (low value, P8 did that).

## Validation commands
```
python3 -m pytest tests/test_tri_state_outcome.py tests/test_tri_state_parsers.py tests/test_flake_triage.py tests/test_quarantine_store.py tests/test_quarantine_add.py -q
wc -l .claude/operations/scripts/outcome_parsers.py .claude/operations/scripts/tri_state_outcome.py .claude/operations/scripts/flake_triage.py .claude/operations/scripts/quarantine_store.py tests/test_tri_state_*.py tests/test_flake_triage.py tests/test_quarantine_*.py tests/helpers_outcome*.py
ruff check src/ tests/ scripts/ .claude/operations/scripts/
mypy
python3 scripts/gen-docs.py --check && python3 scripts/gen-registry.py --check
python3 scripts/check-context-floor.py --check
python3 -m pytest tests/ -q
```
Gate: every script < 300 lines, every test and helper file <= 200 lines (G-040).

## Rollback
All additive: new scripts/tests/helpers plus three prose edits. `git revert` the commit; nothing is installed or registered. `.claude/knowledge/quarantine.jsonl` is created only on the first successful `quarantine add` and is committed when that happens (it is not gitignored); `git rm` it to reset.

## Section 7b (outline only; detailed plan after 7a merges, Tier 3, owner-applied)
Protected hook edits are marked owner-applied: the implementer prepares a patch file and the owner runs it; hook edits are not made by the agent session.
1. `.claude/hooks/pre-push.sh:143-157` (owner-applied): after `bash -c "$test_cmd"`, pipe captured output + rc through `tri_state_outcome.py`; print `Tests: PASSED` only for `pass`; print `Tests: UNMEASURED (<reason>)` for unmeasured. Default decision: configured test_cmd + unmeasured -> `return 1` (a configured suite that ran nothing blocks). `:131-135` unconfigured stays rc 0 (pinned by `tests/test_doctor_gate.py:530-537`).
2. `pre-push.sh:268-270` (owner-applied): summary becomes `Pre-push validation: PASSED (tests unmeasured)` when tests were skipped/unmeasured, so the final verdict stops contradicting the skip line.
3. `.claude/hooks/reflection.py` after `:1080-1081` (owner-applied): refuse a receipt whose `proofOutcome` claims success (pass/green/fixed/resolved) when the ledger has no `task-activity` `mutation-or-delivery` entry after the newest active `task-failure` ("no change since the failure: a rerun is not a fix"). Ledger evidence only; a shell mutation outside `_MUTATING_SHELL` (`reflection-gate.py:79-82`) is invisible, documented as a known hole.
4. `.claude/hooks/reflection-gate.py:373-379` (owner-applied): on PostToolUse for a test command (`_TEST_MARKERS`), run the classifier on the response and record a `test-run` ledger entry `{target, outcome}`; step 3 may then require the latest run of the claimed target to be `pass`.
5. Tests: extend `tests/test_reflection_gate.py` (near `:161`) with: receipt claiming pass with no intervening mutation refused; with a mutation accepted; unmeasured run cannot support a pass claim. Mutants: ignoring the mutation check; counting `unmeasured` as pass; mutation recorded before the failure instead of after.
Existing `is_unchanged_rerun` stays as is.

## Agreed rules checked
Source: `/Users/omarmokhtar/IdeaProjects/claudekit/.claude/plans/phase0-chaosengine-2026-12-13.txt` (`ck decide match` blocks; rules at lines 40, 155, 245, 271, 276, 279, 283, 288, 290). The block for this change's keywords ("test skip flake rerun quarantine", `:282-283`) returned only G-034; no rule specific to test integrity exists.
- G-040 (clean shape, SOLID, files over ~300 / tests over 200 split, no module-level mutable state, one helper for repeated checks): TOUCHED and applied. Scripts split by job (parsers / classifier / triage / quarantine store), each < 300 lines; tests split into five files plus two helper files, each <= 200; no module state (injected `run`, paths, `today`, `randomly`); one `run_cli` and one `load_script` helper. The "first commit scaffolding" half does not apply (existing repo, lint/mypy/CI already wired).
- G-003 (never delete files not in main): not touched; the plan deletes nothing.
- G-034 (games tests in Pro desktop app): not touched (not games).
- G-036 (independent work in parallel): Steps 1-2 (classifier) and 3-4 (triage) are independent except that Step 4 imports Step 2's module; the implementer may run Steps 1 and 3 in parallel, then Steps 2 and 4.
- G-041, G-042: not touched (no Allure, no UI).

## Risk assessment
- Overlap with P8 (`plan-ce-p8-failure-class.md`): P8 classifies a failure as product / non-product / unknown and allows one rerun for `flake`. P7 classifies the RESULT (pass/fail/unmeasured) and owns the 3-rerun flake verdict. They compose; they do not edit the same files and P7 avoids P8's rc 3. Merge order does not matter.
- Parser drift: runner summary formats change. Mitigation: unknown format -> `unmeasured`, never `pass`; fixtures are real captured output, one all-skipped fixture per runner.
- go counts packages without `-v`: `passed` there means "at least one package ran tests"; `--require-passed N` is not meaningful for go without `-v` (reason string says so).
- Coverage-threshold / teardown failures after green tests classify `unmeasured` (decision 6); callers treat unmeasured as non-pass, so a push still blocks once 7b lands, but the message says "gate failed", not "test failed".
- Pytest-randomly probe runs in the triage interpreter; `--randomly present|absent` overrides it when `--cmd` uses another venv. A wrong guess either leaves ordering random (a flake verdict is then less reliable) or yields a runner usage error, which classifies `unmeasured` rather than a wrong verdict.
- Quarantine abuse (owner/ticket faked): format-checked only; deeper validation is out of scope. The file is committed, so every quarantine is visible in review.
- Isolation is process-level only (fresh subprocess, same seed, one test id, per-run timeout), not a container. A test that passes alone but fails in the suite is reported `flake` (order-dependent), which is correct triage but not a root cause.
- God-node / blast radius: 7a edits no code file with fan-in (new scripts, SKILL.md, changelogs; the project graph has no import edges for these), so the hub query is not applicable. 7b touches `pre-push.sh` and `reflection.py`, which `tests/test_dispatch_merge.py:582,684-770` and `tests/test_doctor_gate.py:119,530` exercise; that is why 7b is Tier 3.

## BLOCKING owner decisions (each has a default; the implementer proceeds on the default unless told otherwise)
1. Approve the 7a / 7b split (7a lands without hook edits; 7b waits for owner-applied hook patches). Default: approved.
2. Configured test_cmd that runs zero tests (unmeasured), 7b: block the push (default) or only warn?
3. Quarantine record home and expiry: `.claude/knowledge/quarantine.jsonl`, committed (verified not gitignored), 30-day expiry, newest row per test id (default) or another location/period.
4. Hooks importing the classifier (7b): keep one copy in `.claude/operations/scripts/` and `sys.path`-import it from the hooks (default, G-040 one helper), or duplicate into `.claude/hooks/` to keep hooks self-contained.
5. Confirm audit row 90 is recorded as stale (already HAVE at `reflection-gate.py:272`) and top7 scope is the receipt side only.
6. Classification of a non-zero exit with passed >= 1 and no failures (coverage threshold, crash after summary): `unmeasured` (default) or `fail`. And pytest collection error ("1 error"): `fail` (default) or `unmeasured`.
7. Verdict source for `quarantine add`: it runs triage itself (default, stateless, no verdict file) or reads a persisted verdict file written by `triage`.

## Code quality
Pure functions, table-driven parsers, injected runner/paths/date, no module-level mutable state, scripts under 300 lines, tests under 200 lines each, one `run_cli` helper, one `load_script` helper. Conventional commits, one concern each: `feat(ops): tri-state test outcome classifier`, `feat(ops): flake triage and quarantine record`, `docs(skills): tri-state and flake triage guidance`.
