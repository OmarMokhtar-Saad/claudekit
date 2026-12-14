# Plan: macOS tests run nightly and on manual runs only, not on pull requests

## Status / next step
- Status: draft, round 1 (revised after plan-design-critic and plan-readiness-critic, round 1).
- Next step: /review, then /implement (plan-implementer in worktree
  `/Users/omarmokhtar/IdeaProjects/claudekit-versions`, branch `ci/versions-on-linux`, on top of 3af14d77; this lands
  in PR #159 as a second commit, on purpose, so #159's own run stops waiting for macOS runners).
- Step map: 1 `test` job `if:` and comments; 2 ci-ok skip table and comment; 3 tests; 4 maintainer docs.
- Owner decision: taken 2026-12-14 ("Nightly only" picked over a local macOS status and a changed-files skip).

Tier: 3

Files: `.github/workflows/ci.yml`, `tests/test_ci_workflow_gates.py`, `tests/test_ci_job_layout.py`, `.ai/ARCHITECTURE.md`

## Agreed rules checked
`ck decide match --path` on the files above returns only G-040. Compliance: `test_ci_workflow_gates.py` is 85 lines,
`test_ci_job_layout.py` 181 lines; this plan changes rows and one assertion, adds at most 3 lines, so both stay
under 200. No module-level mutable state; no new helper (the existing `_job` extractors are reused). G-016/G-017/G-028
are followed by this flow. G-035 (full suites on the Pro one at a time) is not touched: nothing new runs on the Pro.

## Overview
The macOS `test` job (2 parts, py3.12) runs on every pull request and waits for scarce GitHub macOS runners.
Evidence, 2026-12-14:
- All 10 queued jobs on the repo at 17:16Z were macOS jobs; GitHub ran about 2 macOS jobs at a time; the oldest
  PR run (`ce/src-no-test`, 16:27Z) had waited about 50 minutes. Linux jobs start at once and finish in 4-7 minutes.
- Value check: of the last 100 completed CI runs, 7 had a failing macOS job; in only 1 (run 49236180338,
  `ce/remote-cred`) did macOS fail while the Linux `coverage` suite passed, and that failure was the timing test
  `tests/test_validator_remote_credentials.py::test_linear_time` on a slow runner, not a macOS behaviour bug.
  So on PRs the macOS job caught no macOS-only defect in 100 runs.

Change: the macOS `test` job runs only on `schedule` (nightly cron `17 1 * * *`) and `workflow_dispatch`. Pull
requests and pushes skip it; `ci-ok` accepts that skip on those two events only. The nightly run still tests macOS
every day, so a bash-3.2/BSD regression (CLAUDE.md hard rule 8) surfaces within a day; GitHub e-mails the owner when a
scheduled run fails. A PR that touches shell or install code can still get macOS before merge by a manual
`gh workflow run ci.yml --ref <branch>`.

Goals: PR CI needs zero macOS runners; nightly and manual runs keep macOS py3.12 in 2 parts; `ci-ok` stays red for
any failure, cancel, or a skip outside the allowed events.

Non-goals: no local macOS status, no ruleset change, no changed-file detection.

## Alternatives considered
- Local macOS status (`local-macos` posted from the Pro, required by the ruleset): rejected. Throughput is no better
  (one suite at a time on the Pro, about 8.5 min, vs about one PR per 9 min on GitHub), the Pro is already loaded
  (8 cores, load average 18-34 at 17:2xZ), the status is self-reported, and the ruleset change would block every open
  PR until someone runs the script for it.
- Changed-files skip (macOS on PRs only when shell/hook/install files change): rejected for now. More moving parts
  (a detector that must fail open, a skip tied to its output) for a job that caught no macOS-only defect in 100 runs.
  Can be added later on top of this if a nightly macOS break slips through.
- Keep macOS on PRs: rejected by the queue evidence above.

## Steps

### 1. `test` job runs on schedule and dispatch only (`.github/workflows/ci.yml`)
All edits are by quoted content, not line number (numbers are from 3af14d77, for orientation only).
- Line 23: replace `    if: ${{ github.event_name != 'push' }}` with
  `    if: ${{ github.event_name == 'schedule' || github.event_name == 'workflow_dispatch' }}`
  (the same expression the `versions` job uses).
- Lines 24-25 (comment under `if:`): replace with
  `    # Nightly and manual runs only: macOS caught no macOS-only defect on PRs in 100 runs and its queue held PRs up`
  `    # to 50 min. The Linux 3.12 suite is the `coverage` job; the other versions run in the `versions` job.`
- Line 30, the whole line `        # Pushes to main skip this job (see its if:): the PR already ran it, and the nightly run covers main.`:
  delete it; line 29's comment (`# macOS always tests Python 3.12; ...`) stays.

### 2. ci-ok accepts the skip on push and pull_request (`.github/workflows/ci.yml`)
- `SKIP_OK` line: `"test": {"push"}` becomes `"test": {"push", "pull_request"}`. The `versions` entry is unchanged.
- The comment line above `ci-ok`, exactly `  # counts as red, except the skips in SKIP_OK (`test` on push, `versions` outside nightly/manual).`:
  replace its parenthesis with
  `(`test` and `versions` outside nightly/manual)`. Replace the line; do not leave the old text beside it.

### 3. Tests
- `tests/test_ci_workflow_gates.py:31-35`: rename `test_macos_test_job_is_skipped_on_push_only` to
  `test_macos_test_job_runs_on_schedule_and_dispatch_only`; the expected `ifs` list becomes
  `["${{ github.event_name == 'schedule' || github.event_name == 'workflow_dispatch' }}"]`. The `name:`-then-`if:`
  regex on line 35 stays. Current body: `block = _job(CI, "test")`; `ifs = re.findall(r"^    if: (.*)$", block, re.M)`;
  `assert ifs == ["${{ github.event_name != 'push' }}"]`; then the regex assert. Only the function name and the `ifs`
  list literal change.
- `tests/test_ci_job_layout.py` `test_ci_ok_accepts_only_the_listed_skips` rows: change
  `("pull_request", "test", "skipped", 1)` to `("pull_request", "test", "skipped", 0)`; add
  `("pull_request", "test", "failure", 1)` and `("pull_request", "test", "cancelled", 1)`. Rows for `schedule` and
  `workflow_dispatch` with `test` skipped stay at 1; the existing `("push", "test", "skipped", 0)` row stays. The test
  already runs the real ci-ok heredoc via `bash -e -c`, and every job other than the row's `job` is fed `success`
  (`needs = {n: {"result": result if n == job else "success"} ...}`), so each row isolates one job's SKIP_OK entry;
  the existing `versions` rows keep guarding the `versions` entry.
- `test_ci_ok_is_green_only_when_every_job_succeeded` is unchanged (it sets no EVENT, so no skip is allowed).

### 4. Maintainer docs (`.ai/ARCHITECTURE.md:136`)
In the CI bullet replace `test matrix (macOS py3.12 in two parts on pull requests, nightly and manual runs, skipped on
pushes to main; the Linux 3.12 suite is the coverage job)` with `test matrix (macOS py3.12 in two parts, nightly and
manual runs only; the Linux 3.12 suite is the coverage job)`, and replace `the macOS test job may be skipped on a push
to main and the versions job on pushes and pull requests` with `the macOS test and versions jobs may be skipped on
pushes and pull requests`. The job count (8) does not change, so line 32 and `.ai/DEPENDENCIES.md` stay.

No changelog.d entry (CI-only, same as #151 and the versions commit). `.ai/SESSION_STATE.md` and
`.ai/CHANGELOG_AI.md` are not edited here (the session updates them at the end of the work period, outside this commit).

## Validation
```bash
cd /Users/omarmokhtar/IdeaProjects/claudekit-versions
# Venv editable-installed to this worktree (present 2026-12-14). If gone: python3 -m venv "$TMPDIR/v" &&
# "$TMPDIR/v/bin/pip" install -e . pytest pytest-xdist, and use that python.
PY=/private/tmp/claude-501/s/540706034639/scratchpad/venv/bin/python
$PY -m pytest tests/test_ci_workflow_gates.py tests/test_ci_job_layout.py tests/test_ci_parallel_suite.py tests/test_ci_versions_job.py -q -p no:cacheprovider
ruby -ryaml -e 'YAML.load_file(".github/workflows/ci.yml")'
ruff check tests/
wc -l tests/test_ci_workflow_gates.py tests/test_ci_job_layout.py   # both < 200
! grep -n "event_name != 'push'" .github/workflows/ci.yml           # exit 0 only when the old if: is gone
grep -c "github.event_name == 'schedule' || github.event_name == 'workflow_dispatch'" .github/workflows/ci.yml  # 2
python3 scripts/gen-docs.py --check
```
Every command must exit 0. The pytest rows are the semantic assertion; the greps only prove the text moved.
After push: the PR run on #159 must show both macOS jobs `skipped` and `ci-ok` green; one `workflow_dispatch` run on
the branch must show the 2 macOS jobs, the 3 `versions` jobs and `ci-ok` green before the owner merges.

## Risks and rollback
- A macOS-only regression merges and is caught by the next nightly run instead of on the PR. Mitigation: nightly
  failure e-mail; manual dispatch for shell/install PRs. Rollback: revert this commit (restores the `!= 'push'` `if:`
  and the old SKIP_OK entry); no state, no ruleset change to undo.
- Scheduled runs fire only on the default branch, so nightly covers `main` only, never a branch before merge.
  Pre-merge macOS for a branch is a manual `gh workflow run ci.yml --ref <branch>`: advice, not a gate (the owner
  chose nightly-only over a path-triggered PR run; that can be added later if a nightly macOS break slips through).
  Merges that land before a red nightly are fixed forward; the revert restores PR macOS for later PRs.
- Value-check caveat: in 6 of the 7 macOS-red runs Linux was red too, so a macOS-only defect could have been masked
  there; the nightly run still catches it within a day.
- `ci-ok` wrongly green: guarded by the parametrized rows in step 3 (failure and cancelled on pull_request stay red;
  skipped on schedule/dispatch stays red).
