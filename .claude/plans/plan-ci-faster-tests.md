# Plan: faster CI - one macOS leg on PRs, parallel test suite

Tier: 3 (edits the CI workflow and the hash-pinned test lock)
Files: .github/workflows/ci.yml, tests/requirements.in, tests/requirements.txt, tests/conftest.py, tests/test_install_signals.py, tests/test_security_hardening.py, tests/test_ci_parallel_suite.py, CHANGELOG.md, .claude/plans/plan-ci-faster-tests.md, .claude/plans/INDEX.md

## Status / next step

- Status: awaiting review. Next step: Step 1.
- Step map: 1 lock, 2 serial marker, 3 workflow, 4 guard test, 5 changelog + index.
- Open owner decisions: none. The owner asked for all three fixes on 2026-12-13.

## Overview

Goal: shorten the wait for CI on a PR without running fewer tests on `main`.

Measured on 2026-12-13 over the last 30 CI runs:
- A CI run starts 4 macOS jobs of ~26 min each. 5 macOS jobs ran at once, 73 were queued.
- The suite (~12,100 tests) runs serially: 16 min on Linux, ~26 min on macOS, 9 times per run.

Three fixes were requested:
1. PRs run one macOS job (Python 3.12). Pushes to `main` keep all four. (Steps 3, 4)
2. Superseded PR runs are cancelled. Already on `main` since #104 (`concurrency:` in ci.yml). No work here.
3. The suite runs in parallel with `pytest-xdist`. (Steps 1-4)

Trial run (`-n 4 --dist loadfile`, Python 3.12, Mac load average 35-300): 12,197 passed, 4 failed.
Two failures are wall-clock assertions in `test_security_hardening.py::test_no_super_linear_backtracking`
(limit 24 s, took 25 s and 40 s); two are `subprocess.TimeoutExpired` in `test_install_signals.py`. Both
files pass when run alone (83 passed). No failure came from tests sharing state. So the fix is to run those
timing-bound tests outside the parallel pass, not to raise their limits.

## Design

Each place that runs the suite makes two passes:
- `pytest tests/ -m "not serial" -n auto --dist loadfile` - everything else, in parallel
- `pytest tests/ -m serial` - timing-bound tests, one at a time

`loadfile` keeps a file's tests on one worker, so module-level fixtures and caches keep working. `-n auto`
gives 4 workers on `ubuntu-latest` and 3 on `macos-latest`.

The flags stay on the CI command line and not in `addopts`: a plain `python3 -m pytest tests/ -q` keeps
running every test serially, so developer docs, hooks and `pre-push.sh` do not change.

The risk of a two-pass design is that a pass disappears and its tests silently stop running. Step 4 pins this.

## Steps

### Step 1 - add xdist to the lock
- `tests/requirements.in`: add `pytest-xdist>=3.6,<3.9` with a comment: 3.9.0 requires Python >= 3.10, the
  same 3.9 floor the header of that file describes. It belongs under that upper-bound rule.
- `tests/requirements.txt`: add, in alphabetical position and in the file's existing format, wheel and sdist
  hashes (read from PyPI's JSON API on 2026-12-13):
  - `execnet==2.1.2` (requires Python >= 3.8)
    - `67fba928dd5a544b783f6056f449e5e3931a5c378b128bc18501f7ea79e296ec`
    - `63d83bfdd9a23e35b9c6a3261412324f964c2ec8dcd8d3c6916ee9373e0befcd`
  - `pytest-xdist==3.8.0` (requires Python >= 3.9, pytest >= 7.0)
    - `202ca578cfeb7370784a8c33d6d05bc6e13b4f25b5053c30a152269fd10f0b88`
    - `7e578125ec9bc6050861aa93f2d59f1d8d085595d6551c2c90b6f4fad8d3a9f1`
- No other pin changes.

### Step 2 - the `serial` marker
- `tests/conftest.py`: add `pytest_configure(config)` registering
  `serial: timing-bound; CI runs it outside the parallel pass`. If the file already defines that hook, extend it.
- `tests/test_install_signals.py`: module-level `pytestmark = pytest.mark.serial` after the imports.
- `tests/test_security_hardening.py`: `@pytest.mark.serial` on `test_no_super_linear_backtracking` only.
- Do not change any time limit or assertion.

### Step 3 - `.github/workflows/ci.yml`
- `test` matrix, `exclude`: add three rows for Python `'3.9'`, `'3.10'` and `'3.13'` whose `os` is
  `${{ github.event_name == 'pull_request' && 'macos-latest' || 'none' }}`. On a push the value is `none`,
  which matches no row, so nothing is excluded. Comment why: macOS runners are the CI bottleneck, and
  Linux legs still cover every Python version on PRs.
- `test`, "Run the full test suite": replace the one command with two steps:
  - "Run the test suite (parallel)": `python -m pytest tests/ -v -m "not serial" -n auto --dist loadfile`
  - "Run the timing-bound tests (serial)": `python -m pytest tests/ -v -m serial`, with
    `if: ${{ !cancelled() }}` so a red first pass does not hide the second's result
- `coverage`, "Enforce security-module coverage": two commands in the same step:
  - first pass: `python -m pytest tests/ -q -m "not serial" -n auto --dist loadfile --cov=src/claudekit/security --cov-report=`
  - second pass: `python -m pytest tests/ -q -m serial --cov=src/claudekit/security --cov-append --cov-report=term-missing --cov-fail-under=85`
  - The 85% floor is checked once, on the combined data. The default `bash -e` stops the step if the
    first pass fails.
- Nothing else in the workflow changes. `package-smoke`, `lint` and the other jobs are seconds long.

### Step 4 - `tests/test_ci_parallel_suite.py`
Read ci.yml as text, like the existing workflow tests (PyYAML is not a test dependency). Cut out a job's block
with the same regex shape as `test_eval_replay.py::test_ci_has_evals_job_with_pinned_actions`. Under 200 lines.
- For each of `test` and `coverage`: the block has exactly one `pytest tests/` command with `-m "not serial"`
  and `-n auto --dist loadfile`, and exactly one with `-m serial` and no `-n`.
- `coverage`: `--cov-append` and `--cov-fail-under=85` are on the serial command, and `--cov-fail-under` is
  not on the parallel one.
- `test`: the three macOS exclude rows exist for 3.9, 3.10 and 3.13, each with the `pull_request` condition,
  and there is none for 3.12. An unconditional `- os: macos-latest` exclude row must fail the test.
- Join backslash-continued lines before matching, so a reformatted command does not break the test.

### Step 5 - changelog and index
- `CHANGELOG.md`: one bullet at the END of the existing `### Changed` section under `[Unreleased]`, not at
  the top. Every open PR inserts at the top, and that is what makes them conflict.
- `python3 scripts/gen-plan-index.py` regenerates `.claude/plans/INDEX.md`.

## Validation commands

```bash
python -m pip install --require-hashes -r tests/requirements.txt
python -m pytest tests/test_ci_parallel_suite.py tests/test_install_signals.py tests/test_security_hardening.py -q
python -m pytest tests/ -m serial --collect-only -q
python3 scripts/gen-plan-index.py --check
ruff check src/ tests/ scripts/ .claude/operations/scripts/
```

Counts must add up: tests collected with `-m serial` plus `-m "not serial"` equals a plain collection.

Mutation proof for Step 4, each reverted after it: delete the serial step; add `-n 2` to it; drop
`--cov-append`; make a macOS exclude row unconditional. Each must turn the new test red.

The lock must also resolve with Python 3.9 (`--dry-run --require-hashes`), the oldest CI leg.

On GitHub, the PR itself is the end-to-end check: exactly one macOS job appears, all Linux legs and
`coverage` are green, and the parallel pass plus the serial pass report the same total as before.

## Rollback

Revert the commit. No data, release or runtime code is involved; `src/` is untouched.

## Risks

- **macOS-only break on 3.9, 3.10 or 3.13 reaches `main`.** Accepted: it needs both that OS and that
  version. The push to `main` still runs all four and turns red.
- **More timing flakes under parallel load on a hosted runner.** 14 test files read a clock; only two failed,
  on a Mac with a load of up to 300. If another one flakes in CI, mark it `serial`; never raise its limit.
- **Order dependence between files hidden by the serial run.** The trial found none, and `loadfile` keeps
  the order inside a file.
- **Coverage drops because a worker's data is lost.** pytest-cov combines xdist workers itself, and the 85%
  floor fails closed.
- **Supply chain.** Two new hash-pinned packages, both from the pytest-dev organisation, CI only.

## Agreed rules checked

- G-001 / G-004: no merge or push to `main`. The branch is pushed and a PR is opened for the owner to merge.
- G-040: lint and test gates stay; the new test file is under 200 lines.
- G-016 / G-017: built by `plan-implementer` after an APPROVED review, without another owner question.
- G-035: the full suite ran once locally, for the trial. The final full run is the PR's own CI.
