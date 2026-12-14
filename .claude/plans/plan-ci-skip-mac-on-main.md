# Plan: skip macOS tests on push to main; stop push runs replacing each other

## Status / next step
- Status: round 1 reviewer APPROVED 92 (not recorded: Files: header format); panel raised 7 majors on test
  strength and step precision. Revised for round 2.
- Next step: /review round 2, then /implement (plan-implementer in worktree
  `/Users/omarmokhtar/IdeaProjects/claudekit-skip-mac`, branch `ci/skip-mac-on-main`, cut from origin/main 031c72b9).
- Step map: 1 concurrency; 2 skip `test` on push; 3 ci-ok accepts that one skip; 4 tests; 5 maintainer doc line.
- Open owner decisions: none (owner picked ideas 3 + 4 on 2026-12-14).

Tier: 3

Files: `.github/workflows/ci.yml`, `tests/test_ci_workflow_gates.py`, `tests/test_ci_job_layout.py`, `.ai/ARCHITECTURE.md`

## Overview
GitHub runs at most 5 macOS jobs at once on our plan (docs.github.com/en/actions/reference/limits). Every push to
`main` re-runs the 2 macOS test shards that already passed on the PR, and each merge's queued run is replaced by the
next merge's (one pending run per concurrency group), so merges both crowd the macOS queue and lose their own CI run.

Goals: on `push` to main, skip the macOS `test` job (the Linux `coverage` suite and all other jobs still run); keep
the macOS job on `pull_request` (py3.12, 2 parts) and on `schedule` / `workflow_dispatch` (4 versions x 2 parts).
Give every push run its own concurrency group so no push run is replaced. `ci-ok` stays green on push when `test`
is skipped, and stays red for a skipped `test` on any other event and for any other skipped job.

Non-goals: path filters, test speedups, sharding changes, merge queue.

Riskiest step: Step 3 (ci-ok). A too-broad "skipped is ok" would let a real skip pass a PR. The rule is narrow: only
job `test`, only when event is `push`, pinned by tests in both directions.

## Implementation steps
1. `.github/workflows/ci.yml` top-level `concurrency.group`: make the last segment
   `${{ github.event.pull_request.number || (github.event_name == 'push' && github.sha) || github.ref }}`.
   PRs keep one group per PR number (the `cancel-in-progress` line stays unchanged, PR-only); each push gets a group
   per commit sha, so a newer merge no longer replaces an older merge's queued run; schedule/dispatch keep the ref
   group. Add a one-line comment above `group:` saying pushes get one group per commit so none replaces another.
2. `ci.yml` job `test`: insert the line `    if: ${{ github.event_name != 'push' }}` immediately after the job's
   `name:` line (the line starting `    name: tests (macos-latest`). Replace the whole comment line
   `# Pull requests and pushes test Python 3.12; nightly and manual runs test every version.` with two lines
   (same indentation): `# Pull requests test Python 3.12; nightly and manual runs test every version.` and
   `# Pushes to main skip this job (see its if:): the PR already ran it, and the nightly run covers main.`
   Leave the matrix expression itself untouched (test_ci_parallel_suite.py pins it).
3. `ci.yml` job `ci-ok`: add `          EVENT: ${{ github.event_name }}` on the line after the existing
   `          NEEDS: ${{ toJSON(needs) }}` line. In the heredoc script keep the `import json, os, sys`,
   `results = ...` and `print(results)` lines; replace ONLY the final line
   `sys.exit(not results or any(r != "success" for r in results.values()))` with these lines at the heredoc's
   existing indentation (10 spaces; the `def` body 4 more):
   ```python
   event = os.environ.get("EVENT", "")
   def ok(job, r):
       return r == "success" or (job == "test" and r == "skipped" and event == "push")
   sys.exit(not results or not all(ok(j, r) for j, r in results.items()))
   ```
   Reword the job's comment ("A skipped or cancelled job counts as red.") to add: except `test` on a push to main,
   which skips on purpose.
4. Tests (no new files). Budget: test_ci_workflow_gates.py 68 -> under 100 lines; test_ci_job_layout.py 159 -> under
   195 lines. PyYAML is not a test dependency (test_ci_job_layout.py docstring), so the tests read the workflow as
   text with each file's existing `_job(...)` helper (regex `^  <name>:\n(.*?)(?=^  \S[^\n]*:\n|\Z)`,
   flags `re.M | re.S`).
   - `tests/test_ci_workflow_gates.py`:
     - in `test_ci_concurrency_cancels_only_pull_requests` add
       `assert "(github.event_name == 'push' && github.sha)" in group`.
     - new `test_macos_test_job_is_skipped_on_push_only`: `block = _job(CI, "test")`; job-level keys have exactly
       4 spaces of indent, so `ifs = re.findall(r"^    if: (.*)$", block, re.M)`; assert
       `ifs == ["${{ github.event_name != 'push' }}"]`; and assert
       `re.search(r"^    name: tests \(macos-latest.*\n    if: ", block, re.M)` (the `if:` follows `name:`).
     - new `test_only_ci_ok_needs_the_test_job`: for every job name matched by `^  ([\w-]+):$` (re.M) in CI's
       `jobs:` section other than `ci-ok`, its block's `^    needs:` line (if any) does not contain `test` as a
       whole word (`\btest\b`). Pins that skipping `test` on push skips nothing else.
   - `tests/test_ci_job_layout.py`:
     - in `test_ci_ok_waits_for_every_other_job` add
       `assert "\n          EVENT: ${{ github.event_name }}\n" in block`.
     - new parametrized `test_ci_ok_accepts_only_a_skipped_test_job_on_push(event, job, result, code)`. NEEDS uses
       the real shape `{job: {"result": r}}` over ALL jobs in the ci-ok `needs:` list, parsed exactly as
       `test_ci_ok_waits_for_every_other_job` parses it (today: test, coverage, checks, evals, package-smoke,
       install-integration); the named job gets `result`, every other job `success`. Run the script exactly as
       `test_ci_ok_is_green_only_when_every_job_succeeded` does (dedent, `bash -e -c`, timeout 60) with env
       `{**os.environ, "NEEDS": json.dumps(needs), "EVENT": event}`. Cases:
       (push, test, skipped, 0), (push, test, success, 0), (pull_request, test, skipped, 1),
       (schedule, test, skipped, 1), (workflow_dispatch, test, skipped, 1), (push, coverage, skipped, 1),
       (push, checks, skipped, 1), (push, test, cancelled, 1), (push, test, failure, 1).
     - Leave `test_ci_ok_is_green_only_when_every_job_succeeded` unchanged (runs with EVENT unset -> same codes).
5. `.ai/ARCHITECTURE.md`, the CI bullet (contains `ci-ok (red unless every other job succeeded)`): change that
   phrase to `ci-ok (red unless every other job succeeded; the macOS test job counts as ok when skipped on a push to
   main)`, and in the same bullet change `py3.12 on pull requests` to `py3.12 on pull requests, skipped on pushes to
   main`.

No changelog.d file: CI-only change, nothing user-visible.

## Validation commands
```bash
cd /Users/omarmokhtar/IdeaProjects/claudekit-skip-mac
python3 -m pytest tests/test_ci_workflow_gates.py tests/test_ci_job_layout.py tests/test_ci_parallel_suite.py -q
ruby -ryaml -e 'YAML.load_file(".github/workflows/ci.yml")'   # YAML still parses (ruby ships with macOS)
ruff check tests/test_ci_workflow_gates.py tests/test_ci_job_layout.py
wc -l tests/test_ci_workflow_gates.py tests/test_ci_job_layout.py   # each < 200
```
Pass criteria: all four commands above. Optional, not a criterion: `actionlint .github/workflows/ci.yml` if
installed. Post-merge check (main session, not the implementer): the PR run shows both macOS parts; the push run on
main shows `test` skipped and `ci-ok` green (`gh run view`).

## Alternatives rejected
- Path filters (skip macOS when no mac-relevant file changed): needs a curated path list that drifts; bigger change.
- Run 1 macOS shard on push instead of 0: still spends macOS slots on tests that already passed on the PR.
- Merge queue (`merge_group`): needs branch protection (main has none) and still runs macOS per batch.

## Rollback plan
Revert the single commit (or the PR's squash commit) on main; the workflow returns to running macOS on push.

## Risk assessment
- A macOS-only break caused by two PRs that each passed alone surfaces at the nightly run (<=24 h), not on the
  merge. Accepted by the owner (2026-12-14). `workflow_dispatch` still runs the full macOS matrix on demand.
- Per-sha push groups mean several push runs can run at once after a burst of merges; they ask only for Linux
  runners, so the 5-slot macOS cap is untouched. No ci.yml job writes caches, artifacts or shared state that a
  parallel run on main could race.
- ci-ok widening is limited to one job and one event, pinned by tests in both directions.
- `main` is not branch-protected (API 404), so no required-check names change.

## Agreed rules checked
`ck decide match --path .github/workflows/ci.yml --text "skip macOS tests on push to main"`: no rule matched.
G-001/G-004 (hermes-next merge rules) do not apply: claudekit lands through GitHub PRs; the owner merges.
G-040: no new project; test files stay under 200 lines.
