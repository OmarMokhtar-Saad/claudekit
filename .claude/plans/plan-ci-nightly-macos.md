# Plan: full macOS matrix once a night, one macOS leg everywhere else

Tier: 3 (edits the CI workflow)
Files: .github/workflows/ci.yml, tests/test_ci_parallel_suite.py, tests/test_ci_workflow_gates.py, CHANGELOG.md, .claude/plans/plan-ci-nightly-macos.md, .claude/plans/INDEX.md

## Status / next step

- Status: awaiting review. Next step: Step 1.
- Step map: 1 workflow, 2 tests, 3 changelog + index.
- Open owner decisions: none. The owner approved this on 2026-12-13 after being told its cost (see Risks).
- Stacked on branch `ci/faster-tests` (`plan-ci-faster-tests.md`), whose edits are already in this worktree.
  Its PR merges first; this one goes to `main` after it.

## Overview

Goal: merges to `main` stop filling the macOS runner queue that PRs wait in.

After `ci/faster-tests`, a PR runs one macOS leg (Python 3.12) and a push to `main` still runs four. About
5 macOS jobs ran at once on 2026-12-13, so a few merges in a row still hold up every open PR.

Change: a push to `main` also runs one macOS leg. All four run in a nightly scheduled run, and on demand.

Non-goals: no change to Linux legs, to the two-pass suite, or to what a PR runs.

## Alternatives considered

- **Keep four legs on push.** Finds a version-specific macOS break right after the merge, but keeps the queue.
- **A separate nightly workflow file.** Duplicates the `test` job's setup steps, which then drift.
- **Drop macOS 3.9, 3.10 and 3.13 entirely.** Those versions would never be tested on macOS.

## Steps

### Step 1 - `.github/workflows/ci.yml`
- `on:` gets two more triggers after `pull_request`:
  - `schedule:` with `- cron: '17 1 * * *'` (01:17 UTC; off the hour, when GitHub's queue is long)
  - `workflow_dispatch:` with no inputs, so the full matrix can be run by hand before a release
- `test` matrix, the three macOS `exclude` rows (3.9, 3.10, 3.13): the `os` value becomes
  `${{ contains(fromJSON('["schedule", "workflow_dispatch"]'), github.event_name) && 'none' || 'macos-latest' }}`.
  Scheduled and manual runs exclude nothing (`none` matches no row); every other event drops the three legs.
  Update the comment above the rows to say so.
- `concurrency.group` becomes
  `ci-${{ github.workflow }}-${{ github.event_name }}-${{ github.event.pull_request.number || github.ref }}`.
  Reason: a scheduled run and a push share `refs/heads/main`. In one group GitHub keeps only the newest
  pending run, so a push could silently drop a waiting nightly run. `cancel-in-progress` does not change.
- The other jobs also run at night, on Linux. Steps gated on `pull_request` are skipped there, as on a push.

### Step 2 - tests
- `tests/test_ci_parallel_suite.py`: replace `PR_OS` with the new expression, named `REDUCED_OS`, and rename
  `test_macos_excluded_only_on_pull_requests` to `test_macos_legs_dropped_except_nightly_and_manual`. The other
  tests keep their meaning. Add one test: the `on:` block has a `schedule:` with exactly one cron entry, and
  has `workflow_dispatch:`. Without the schedule, three macOS legs would never run anywhere.
- `tests/test_ci_workflow_gates.py::test_ci_concurrency_cancels_only_pull_requests`: also assert that the
  `group:` line contains `github.event_name`. Existing assertions stay.

### Step 3 - changelog and index
- `CHANGELOG.md`: in the existing "**Faster CI.**" bullet, replace the sentence about which macOS legs run: PRs
  and pushes run one, all four run nightly, and the workflow can be started by hand, which is worth doing
  before a release. No new bullet.
- `python3 scripts/gen-plan-index.py` regenerates `.claude/plans/INDEX.md`.

## Validation commands

```bash
python -m pytest tests/test_ci_parallel_suite.py tests/test_ci_workflow_gates.py -q
python3 scripts/gen-plan-index.py --check
ruff check src/ tests/ scripts/ .claude/operations/scripts/
```

Mutation proof, each reverted after it and its failing assertion pasted in the report: remove the `schedule:`
block; make one exclude row a plain `macos-latest`; drop `github.event_name` from the concurrency group.

On GitHub:
- The PR run shows exactly one macOS `tests (...)` job. This proves the `macos-latest` side of the expression.
  If GitHub rejects the workflow file, this run shows it before the merge.
- After the merge, the push run shows one macOS job. Then one manual run (`gh workflow run ci.yml --ref main`)
  must show 8 `tests (...)` jobs, 4 of them macOS. That proves the `none` side, which the nightly run uses.
- If a run shows the wrong legs, revert this commit.

## Rollback

Revert the commit. No runtime code, data or release step is involved.

## Risks

- **A break only on macOS with Python 3.9, 3.10 or 3.13 is found the next morning, not after the merge.**
  Accepted by the owner. Linux covers every version on each PR, and macOS 3.12 runs on each PR and push.
- **Nobody notices a red nightly run.** GitHub emails the person who last edited the cron line, and the run
  shows on the Actions page. No extra alerting is built here.
- **GitHub turns off schedules in public repos after 60 days without activity.** A manual run still works.
- **A release could ship before the nightly run.** Run the workflow by hand before tagging.

## Agreed rules checked

- G-001 / G-004: no push or merge to `main`; a PR is opened for the owner to merge.
- G-016 / G-017: built by `plan-implementer` after an APPROVED review.
- G-040: gates stay; both test files stay under 200 lines.
