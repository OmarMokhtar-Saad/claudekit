# Plan: less CI queueing - faster guard tests, fewer jobs, closed gaps

Tier: 3 (edits the CI, security and release workflows)
Files: tests/test_concurrency_guard.py, .github/workflows/ci.yml, .github/workflows/security.yml, .github/workflows/release.yml, tests/test_ci_parallel_suite.py, tests/test_ci_job_layout.py, tests/test_shell_lint.py, .ai/ARCHITECTURE.md, .ai/DEPENDENCIES.md, CHANGELOG.md, .claude/plans/plan-ci-fewer-jobs.md, .claude/plans/INDEX.md

## Status / next step

- Status: awaiting review. Next step: Step 1.
- Step map: 1 guard tests (PR 1), 2 fewer jobs (PR 2), 3 gaps (PR 3), 4 changelog, docs, index (in each PR).
- Three PRs, in order. PR 2 and PR 3 both edit `ci.yml`, so PR 3 starts after PR 2 is merged.
- Only PR 3's commit carries `Plan-Id: ci-fewer-jobs`: the first commit with the trailer marks the plan `executed`.
- Open owner decisions: none block this plan. Branch protection is the owner's to switch on after PR 3.

## Overview

Measured 2026-12-14. A PR starts 18 jobs (17 in `ci.yml`, 1 in `security.yml`). GitHub allows 20 jobs at once
on Free and 40 on Pro, and 5 macOS jobs on either (https://docs.github.com/en/actions/reference/limits). With
about 8 PRs open, jobs wait in a queue. Nothing was stuck.

| Waste | Measured |
| --- | --- |
| `test_concurrency_guard.py` starts one Python process per case | 204 s of the 1007 s of test time on the Linux 3.10 leg |
| Linux 3.12 runs the whole suite twice, in `test` and in `coverage` | about 390 s per PR |
| 8 jobs of 5-28 s each take a runner slot and repeat the setup | 8 of 18 slots |

Goal: a PR starts 11 jobs, with every check that runs today still running.

Non-goals:
- Dropping Linux 3.10 or 3.13 from PRs. That lowers PR coverage and is the owner's choice.
- actionlint and zizmor. They need a first local run to size their findings; that is a separate change.
- Replacing the `pytest` and `setuptools` pins that `security.yml` ignores until 2027-03-01.
- An alert for a failed nightly run.

## Alternatives considered

- **Keep `test` on Linux 3.12 and make `coverage` main-only.** Then a PR could drop below the 85% floor unseen.
- **Merge `evals`, `package-smoke` and `install-integration` too.** Each needs its own clean install, and
  `tests/test_eval_replay.py:407-421` pins `evals`.

## Steps

### Step 1 - guard tests in-process (PR 1)

`tests/test_concurrency_guard.py`: new `_run_in_process(payload, env, cwd)` replaces the environment, cwd and
stdin, captures both streams, calls `guard.main()` and restores everything in `finally`. `run_guard` uses it only
when the case has no raw payload, no extra env, a set profile and the default cwd. All other cases still start the
real hook, so the entry point, exit code and streams stay covered. No case is removed. The guard has no mutable
module state. Remove the local `import sys` in `TestStateAwareDefaultCwd`, now a module import.

### Step 2 - fewer jobs (PR 2)

`.github/workflows/ci.yml`:
- `test`: add the exclude row `ubuntu-latest` / `'3.12'`, with a comment that `coverage` is that leg.
- `coverage`: add `name: tests + coverage (ubuntu-latest, py3.12)`; the job id stays. Split the pytest command
  into a parallel step and a serial step, flags unchanged, both with `if: ${{ !cancelled() }}`. Today a red gate
  above them, or a red parallel pass, hides test results; this job is now the only Linux 3.12 run, so it must not.
- New job `checks` replaces `lint`, `docs-drift`, `dangling-hooks`, `shellcheck`, `permission-gate`, `structure`,
  `validate-registry` and `supply-chain-pins`: one checkout with `fetch-depth: 0`, Python 3.12, one
  `pip install ruff==0.16.5 mypy`, then every existing step with its name, command and comment unchanged. Each
  check step gets `if: ${{ !cancelled() }}`, so one red check does not hide the others.
- Every Linux shellcheck install becomes
  `command -v shellcheck || (sudo apt-get update && sudo apt-get install -y shellcheck)`. Both Ubuntu images ship
  it, and the apt call has failed with a 403.

`.github/workflows/security.yml`: remove "Validate shell scripts", a copy of the check in `checks`.
`tests/test_shell_lint.py:15`: the skip reason names `ci.yml` only.

Tests, in `tests/test_ci_parallel_suite.py`:
- `test_macos_py312_is_never_excluded` looks at non-`ubuntu-latest` rows only.
- New: `ubuntu-latest` / `3.12` is excluded, and `coverage` uses `ubuntu-latest` with Python `'3.12'`. Together
  they prove that the leg moved and was not lost.
- New: both `coverage` pytest steps carry `!cancelled()`.

Tests, in a new `tests/test_ci_job_layout.py` (under 200 lines):
- New: `checks` contains each command moved from the 8 jobs, one parametrized row per command.
- New: every `checks` step after setup carries `!cancelled()`.

### Step 3 - gaps (PR 3)

`ci.yml`, `security.yml`, `release.yml`:
- `timeout-minutes` on every job: 45 for `test` (slowest passing job today: 1010 s), 30 for `coverage` and
  `release`, 15 for the rest. GitHub's default is 6 hours.
- `persist-credentials: false` on every checkout. No step pushes with git; `action-gh-release` uses its own token
  input.

`security.yml`: the same `concurrency` block as `ci.yml`, with the group prefix `security-`.

`release.yml`: checkout with `fetch-depth: 0`, because `test_kit_update_e2e` reads older blobs. Run the suite as
the same parallel and serial steps as `ci.yml`. The serial step here has no `if:`, so a red parallel pass stops the
release.

`ci.yml`: new last job `ci-ok`, with `needs:` naming every other job and `if: ${{ always() }}`. It passes
`${{ toJSON(needs) }}` through `env:` to a short Python script that fails unless every `result` is `success`;
`failure`, `cancelled` and `skipped` all fail it. It is the one check a branch rule needs to require. It does not
cover `security-scan`, which is in another workflow and must be required separately.

Tests, in `tests/test_ci_job_layout.py`, over all three workflow files:
- Every job has `timeout-minutes`, and every checkout has `persist-credentials: false`.
- `ci-ok` needs exactly the set of all other `ci.yml` jobs, so a new job cannot be forgotten, and carries
  `always()`.
- The script taken from the file exits 0 for all `success`, and 1 for each of `failure`, `cancelled`, `skipped`.
- The release job has one parallel and one serial pass, with no `if:` on either.

### Step 4 - changelog, docs, index (each PR)

`CHANGELOG.md` `[Unreleased]`: one line per PR. PR 2 also corrects the job counts in `.ai/ARCHITECTURE.md:32` and
`.ai/DEPENDENCIES.md:13`. Regenerate `INDEX.md` after each commit.

## Validation commands

```bash
python -m pytest tests/test_concurrency_guard.py tests/test_ci_parallel_suite.py tests/test_ci_workflow_gates.py tests/test_ci_job_layout.py tests/test_shell_lint.py tests/test_fleet_skill_phase_a.py tests/test_eval_replay.py tests/test_delivery_contract_smoke.py -q
ruff check src/ tests/ scripts/ .claude/operations/scripts/
python3 scripts/gen-docs.py --check
python3 scripts/gen-plan-index.py --check
```

Mutation proof, each reverted afterwards:
- Step 1: make the guard's `__main__` ignore the exit code. Done on the prototype: 28 cases fail.
- Step 2: remove the `checks` ruff step; remove `!cancelled()` from a `coverage` step.
- Step 3: remove one job from `ci-ok` `needs`; let its script accept `skipped`; drop one `timeout-minutes`.

Each PR is its own end-to-end check. PR 1 reports the same test total as before. PR 2 starts 10 jobs (9 in `ci.yml`,
1 in `security.yml`). PR 3 starts 11, and `ci-ok` is green. `release.yml` cannot run without a tag, so only the
text tests cover it.

## Rollback

Revert the PR. Nothing here touches `src/`, data or a published release.

## Risks

- **An in-process case leaks state into the next one.** Environment, cwd and stdin are restored in `finally`, and
  the guard keeps no mutable module state. 3786 cases pass.
- **A check is lost in the merge.** The parametrized test lists every moved command.
- **`checks` fails at setup and every check turns red.** The log shows the setup step first. It fails closed.
- **A required check is renamed.** `main` has no branch protection today (API 404), so nothing depends on names.
- **`ci-ok` goes green over a red job.** Its script fails on anything but `success`, and a test runs it.
- **The release suite is first exercised at release time.** Accepted: it uses the same two commands as `ci.yml`,
  and a failure stops before publishing.

## Agreed rules checked

- G-001 / G-004: no merge or push to `main`. Branches are pushed and the owner merges the PRs.
- G-016 / G-017: built after an APPROVED review without another owner question.
- G-035: no extra local full suite; each PR's CI is the full run.
- G-040: every lint, type and test gate stays, and test files stay under 200 lines. `test_concurrency_guard.py` is
  already far over; splitting it is separate work.
