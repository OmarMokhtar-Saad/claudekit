# Plan: macOS first in CI, one Linux job for Windows (WSL)

Tier: 3 (edits the CI workflow)
Files: .github/workflows/ci.yml, tests/test_ci_parallel_suite.py, .ai/ARCHITECTURE.md, .ai/DEPENDENCIES.md, .ai/CODING_STANDARDS.md, .ai/TESTING_GUIDE.md, CHANGELOG.md, .claude/plans/plan-ci-mac-first.md, .claude/plans/INDEX.md

## Status / next step

- Status: awaiting review. Next step: Step 1.
- Step map: 1 workflow, 2 tests, 3 docs, changelog and index.
- **Open owner decision: the one Linux suite.** The owner asked for macOS and Windows only, and this plan keeps one
  Linux suite. Not confirmed by the owner. They were told on 2026-12-14, and the pull request says it first, so
  merging it is the decision. Options:
  (a) keep `coverage` on Linux as the check for Windows through WSL (this plan, recommended);
  (b) move the coverage floor to macOS and test no Linux, which leaves Windows users without any check;
  (c) port the installer and hooks to native Windows, then add a Windows job: a separate, larger plan.
  (a) is built first because (b) is a small change on top of it.
- Owner request, 2026-12-14: "we don't need linx just mac and windows remove all what
  make it slow and we don't use it".

## Overview

Goal: CI tests only the systems the owner uses, and a pull request is not held up by one slow job.

Measured on #134 (run of 2026-12-14): the macOS job took 12m15s, 670 s of it the parallel pass. The Linux test
jobs took 4m38s to 7m48s at the same time. So removing Linux jobs alone does not shorten the wait.

**Windows.** ClaudeKit does not run on native Windows: `README.md:427` requires WSL, which is Linux. The one Linux
suite that stays (`coverage`, Python 3.12) is therefore the Windows check. It also holds the security coverage floor.

Changes:
1. Remove the three other Linux suite runs (3.9, 3.10, 3.13) from the `test` matrix.
2. Split the macOS suite into two parts on two runners.

Result: a pull request runs 3 suite jobs instead of 5 (2 macOS parts and `coverage`), 9 jobs in all instead of 11.
Expected wait: about 7 minutes instead of 13.

Non-goals: no test is removed. The short jobs (`checks`, `evals`, `package-smoke`, `install-integration`, `ci-ok`,
`security-scan`) stay on Linux runners: each takes under 30 s and they test the kit, not Linux. No native Windows
port. `release.yml` is unchanged.

## Alternatives considered

- **Remove every Linux job.** WSL users would have no check, and the coverage floor would move to macOS, the
  slowest runner.
- **Add a `windows-latest` job.** The installer and the hooks need Bash on a Unix-like system, so it would be red
  until someone ports them. Not asked for as a port.
- **Three macOS parts.** Estimated 536, 753 and 685 worker seconds against 845 and 1129 for two. The third part
  saves about 2 minutes that `coverage` (6m40s) would mostly hide, and uses another scarce macOS runner.
- **A sharding plugin.** A new dependency for one line of shell.

## Step 1: `.github/workflows/ci.yml`, job `test`

Replace `name`, `strategy` and `runs-on`:

```yaml
    name: tests (macos-latest, py${{ matrix.python-version }}, part ${{ matrix.part }} of 2)
    strategy:
      fail-fast: false
      matrix:
        # Pull requests and pushes test Python 3.12; nightly and manual runs test every version.
        python-version: ${{ fromJSON(contains(fromJSON('["schedule", "workflow_dispatch"]'), github.event_name) && '["3.9", "3.10", "3.12", "3.13"]' || '["3.12"]') }}
        # macOS is the slowest runner, so two of them share the test files.
        part: [1, 2]
    runs-on: macos-latest
```

A comment inside the job, with no line ending in a colon (the `_job` helper in `test_ci_job_layout.py` would end the
job there), says that the Linux suite is `coverage`, and that it stands for Windows through WSL.

Remove the step `Install shellcheck (Linux)` and the `if: runner.os == 'macOS'` of the macOS one.

Parallel step: every second test file, by name, so a new file joins a part without any list to maintain. `ls` on an
empty match fails the step, because GitHub runs `bash -e`; `shell: bash` adds `pipefail`.

```yaml
      - name: Run the test suite (parallel)
        shell: bash
        env:
          PART: ${{ matrix.part }}
        run: |
          FILES=$(ls tests/test_*.py | awk -v part="$PART" 'NR % 2 == part % 2')
          test -n "$FILES"  # with no file named, pytest would run the whole folder
          python -m pytest $FILES -v -m "not serial" -n auto --dist loadfile
```

Serial step: whole `tests/` folder, unchanged command, on part 1 only (the lighter part):
`if: ${{ !cancelled() && matrix.part == 1 }}`.

All test files are directly in `tests/` (checked 2026-12-14: none in a subfolder, none named `*_test.py`).

`coverage` is unchanged.

## Step 2: `tests/test_ci_parallel_suite.py`

Remove `REDUCED_OS`, `_exclude_rows` and the tests of the exclude list. `_pytest_commands` also accepts
`pytest $FILES`. Update the serial-step test to the new `if:`. New tests:

- The `test` job has `runs-on: macos-latest`, and no `ubuntu` in it.
- The version expression: scheduled and manual events give the four versions, every other event gives only 3.12.
- **The two parts together are the whole suite.** Take the `FILES=` line from the workflow file, run it with bash for
  each value in `part:`, and compare with every `test_*.py` found recursively under `tests/`. No file is missing
  and none is in both. Recursive, so a test added in a subfolder turns this red instead of being skipped.
- The step stops before pytest when the split gives no file (the same lines, run in an empty `tests/` folder).
- The serial pass runs for exactly one part, and on the whole folder.
- `coverage` runs on `ubuntu-latest` with Python 3.12.

## Step 3: docs

`.ai/ARCHITECTURE.md:136`, `.ai/DEPENDENCIES.md:25`, `.ai/CODING_STANDARDS.md:5` and `.ai/TESTING_GUIDE.md:3`: the new
matrix. CHANGELOG: one line under `### CI gates`,
and correct the older unreleased lines there if they contradict it. Regenerate `INDEX.md` after the commit and amend.

## Validation commands

```bash
python -m pytest tests/test_ci_parallel_suite.py tests/test_ci_job_layout.py tests/test_ci_workflow_gates.py -q
ruff check src/ tests/ scripts/ .claude/operations/scripts/
python3 scripts/gen-plan-index.py --check
```

Mutation proof, each reverted: make the `awk` condition drop part 2; change `part: [1, 2]` to `[1]`; remove `test -n`; remove
`matrix.part == 1`; add a `ubuntu-latest` run to `test`. Each must turn a test red.

On GitHub, before merge: 9 jobs start, 3 of them suites. Passed plus skipped plus xfailed of the two macOS parallel
parts adds up to the single job's total (12916 on #134, plus or minus the tests this PR changes). After the merge, one
manual run (`gh workflow run ci.yml --ref main`) must show 8 macOS jobs.

## Rollback

Revert the commit. No runtime code, data or release step is involved.

## Risks

- **A break only on Python 3.9, 3.10 or 3.13 is found the next morning, not on the pull request.** `ruff` (target
  py39) still runs on each one and catches newer syntax. A manual run before a release covers all four.
- **Python 3.9, the oldest supported version, is tested on no pull request.** `ruff` and `mypy` catch syntax and some
  API use, not behaviour. The nightly macOS run is the first real 3.9 run.
- **Ubuntu 24.04 is no longer tested.** It was there only because `ubuntu-latest` (26.04) has no Python 3.9. Its stricter
  AppArmor rules for sandboxes are then untested too, apart from what 26.04 shares with it.
- **Linux with another Python than 3.12 is no longer tested.** This is what the owner asked for. README still says
  Linux works, and the Linux 3.12 run supports that.
- **The nightly run needs 8 macOS jobs.** About 5 run at once, so it takes two rounds. Nobody waits for it.
- **Each pull request uses 2 macOS runners instead of 1**, for about half as long each.
- **The parts drift out of balance.** Only speed suffers.
- **Job names change.** `main` has no required checks yet; `ci-ok` keeps its name and needs the `test` job as a whole.

## Agreed rules checked

- G-001 / G-004: no push or merge to `main`; a PR is opened for the owner to merge.
- G-016: built after an APPROVED review without another owner question.
- G-035: no extra local full suite; the PR's CI is the full run.
- G-040: gates stay; the test file stays under 200 lines.
