# Plan: run the extra Python versions on Linux; macOS tests only 3.12

## Status / next step
- Status: round 1 REJECTED 84 (no Agreed rules section; job count missed in ARCHITECTURE.md:32 and
  DEPENDENCIES.md:13); panel 4 majors (alternatives, Linux timing, ci-ok test binding, block-scoped tests). Revised
  for round 2.
- Next step: /review round 2, then /implement (plan-implementer in worktree
  `/Users/omarmokhtar/IdeaProjects/claudekit-versions`, branch `ci/versions-on-linux`, cut from origin/main 69adef58).
- Step map: 1 macOS matrix 3.12 only; 2 new `versions` Linux job; 3 ci-ok skip table; 4 tests; 5 maintainer docs.
- Open owner decisions: none (owner said "finish all ci works" on 2026-12-14; this is the open idea "move tests that
  don't need macOS to Linux", narrowed to the Python-version axis).

Tier: 3

Files: `.github/workflows/ci.yml`, `tests/test_ci_parallel_suite.py`, `tests/test_ci_job_layout.py`, `tests/test_ci_versions_job.py`, `.ai/ARCHITECTURE.md`, `.ai/DEPENDENCIES.md`

## Agreed rules checked
`ck decide match --path` on every file above returns only G-040. Compliance: every test file stays under 200 lines
(`test_ci_parallel_suite.py` 184 now, `test_ci_job_layout.py` 177 now, the new file is capped at 120); the new test
file reuses the existing block/pass extractors by importing them (`from test_ci_parallel_suite import _job_block,
_passes`; `tests/` is already on `sys.path`, as `test_ceiling_raise.py` imports `ceiling_raise_helpers`), so no
extractor is duplicated. No module-level mutable state is added. G-016/G-017 (approved plan built by
plan-implementer) and G-028 (plan review) are followed by this flow. No rule is superseded.

## Overview
GitHub runs at most 5 macOS jobs at once on our plan, and macOS arm64 runners are short (run annotation: "Due to
capacity constraints, jobs targeting macOS arm64 runners may experience longer queue times"). Evidence, 2026-12-14:
- PR #151: `tests (macos-latest, py3.12, part 1 of 2)` ended with "The job was not acquired by Runner of type hosted
  even after multiple attempts", so `ci-ok` went red on the PR.
- Manual full run 49332857925 (`workflow_dispatch`, 8 macOS jobs): 75 minutes after dispatch only 1 of 8 macOS jobs
  had run; 7 were still queued. The nightly cron (added in #120 today, never run yet) asks for the same 8 jobs.

The version axis does not need macOS: what is macOS-specific (bash 3.2, BSD tools, `/usr/bin` paths) does not depend
on the Python minor version. So macOS keeps py3.12 in 2 parts on every event that runs it, and py3.9/3.10/3.13 run
on Linux in a new `versions` job on `schedule` and `workflow_dispatch` only. Nightly macOS demand drops from 8 jobs
to 2; PR demand stays 2.

Goals: PR and nightly macOS demand is 2 jobs; every supported Python version still runs the full suite nightly;
`ci-ok` stays red for any job that fails, is cancelled, or is skipped outside its allowed events.

Non-goals: path filters, xdist mode, the PR matrix, the coverage job, release.yml, a composite action.

Definition of Done extras: no `changelog.d/` entry (CI-only, nothing changes for users, as in #151);
`.ai/SESSION_STATE.md` / `.ai/CHANGELOG_AI.md` are not touched (CI-only, same as #151).

## Alternatives considered
- **Run every version only on Linux, drop macOS from nightly**: rejected - macOS 3.12 is the only nightly proof of
  bash 3.2 / BSD behaviour on main (pushes skip macOS since #151).
- **Rotate one extra version per night on macOS** (4 jobs): rejected - still 2x today's PR demand every night on a
  runner pool that could not start 7 jobs in 75 minutes, and a version is tested only every third night.
- **Larger or self-hosted macOS runner**: rejected - larger runners need Team/Enterprise and share the macOS cap
  (docs.github.com, larger runners); self-hosted means owning a Mac runner and its security, out of scope.
- **Longer queue tolerance or retry**: rejected - the 45-minute queue discard is GitHub's, not configurable; a
  retry re-queues into the same shortage.
- **Fold the versions into the `coverage` job as a matrix**: rejected - coverage also carries the PR-only
  differential gates and the coverage floor; a matrix there would run them 4x or need per-version `if:`s.
- **xdist `worksteal` instead**: rejected by a local trial 2026-12-14, `-n 3`: loadfile 652 s, worksteal 702 s,
  both 13233 passed.

## Risks
- **A bug only on macOS AND only on py3.9/3.10/3.13** is no longer caught. Each axis stays covered (Linux per
  version, macOS on 3.12); the cross product is the accepted gap.
- **Timing**: the Linux `coverage` job on `ubuntu-latest` (4 vCPU, `-n auto --dist loadfile`) ran the whole suite
  in 5 min 4 s plus 18 s serial on 2026-12-14 (run 49327741998), with coverage on. `timeout-minutes: 30` is about
  5x that. On a timeout the job is cancelled and `ci-ok` is red (cancelled is never ok).
- **py3.9/3.10/3.13 have never run on Linux CI**: they may surface Linux-only failures. The pre-merge
  `workflow_dispatch` on the branch (Validation) proves them before merge; the PR run alone never starts `versions`.
- **Who sees a nightly failure**: GitHub emails failed scheduled runs to the user who last changed the cron (the
  owner). Branch ruleset 29496345 requires only `ci-ok`, not per-matrix names, so renamed matrix jobs cannot leave a
  required check pending.
- **Step copies drift**: the `versions` install/suite steps copy `test`'s. Test (f) and (d) below pin the copies;
  a composite action is not used because each copied step is one line.

## Implementation steps
1. `.github/workflows/ci.yml` job `test`:
   - Replace the line `        python-version: ${{ fromJSON(contains(fromJSON('["schedule", "workflow_dispatch"]'), github.event_name) && '["3.9", "3.10", "3.12", "3.13"]' || '["3.12"]') }}`
     with `        python-version: ['3.12']`.
   - Replace the comment line `        # Pull requests test Python 3.12; nightly and manual runs test every version.` with
     `        # macOS always tests Python 3.12; the other versions run on Linux in the versions job.` Keep the next
     comment line (pushes skip this job) unchanged.
   - Replace the comment line `    # The Linux suite is the `coverage` job, which also stands in for Windows through WSL.` with
     `    # The Linux 3.12 suite is the `coverage` job (it also stands in for Windows through WSL); the other` and
     `    # versions run on Linux in the `versions` job.`
   - `name:` is unchanged.
2. `ci.yml`: add job `versions` directly after job `test`, before `  coverage:`. Exact YAML (two-space job indent,
   like the file):
   ```yaml
     versions:
       name: tests (ubuntu-latest, py${{ matrix.python-version }})
       # Nightly and manual runs only: Python 3.9/3.10/3.13 on Linux, so the macOS queue carries only 3.12.
       if: ${{ github.event_name == 'schedule' || github.event_name == 'workflow_dispatch' }}
       strategy:
         fail-fast: false
         matrix:
           python-version: ['3.9', '3.10', '3.13']
       runs-on: ubuntu-latest
       timeout-minutes: 30
       steps:
         - uses: actions/checkout@<same 40-hex sha and "# v7.0.1" comment as the test job>
           with:
             persist-credentials: false
             fetch-depth: 0
         - uses: actions/setup-python@<same 40-hex sha and "# v7.1.0" comment as the test job>
           with:
             python-version: ${{ matrix.python-version }}
         - name: Install package + test deps
           run: |
             python -m pip install --upgrade pip
             pip install -e .
             pip install --require-hashes -r tests/requirements.txt
         - name: Install shellcheck
           run: command -v shellcheck || (sudo apt-get update && sudo apt-get install -y shellcheck)
         - name: Install ruff
           run: pip install ruff==0.16.5
         - name: Run the test suite (parallel)
           run: python -m pytest tests/ -q -m "not serial" -n auto --dist loadfile
         - name: Run the timing-bound tests (serial)
           if: ${{ !cancelled() }}
           run: python -m pytest tests/ -q -m serial
   ```
   Copy the two `uses:` lines character for character from the `test` job (the SHA-pin guard checks them).
3. `ci.yml` job `ci-ok`:
   - `needs:` becomes `[test, versions, coverage, checks, evals, package-smoke, install-integration]`.
   - In the heredoc, replace the two lines `def ok(job, r):` / `    return r == "success" or (job == "test" and r == "skipped" and event == "push")`
     with:
     ```python
     SKIP_OK = {"test": {"push"}, "versions": {"push", "pull_request"}}
     def ok(job, r):
         return r == "success" or (r == "skipped" and event in SKIP_OK.get(job, ()))
     ```
     (same indentation as the old lines; `event` is already read from `EVENT`). The step name, `print(results)` and
     the `sys.exit(...)` line stay.
   - Replace the comment line `  # counts as red, except `test` on a push to main, which skips on purpose. `security-scan` lives in security.yml and must be required separately.`
     with `  # counts as red, except the skips in SKIP_OK (`test` on push, `versions` outside nightly/manual).` and
     `  # `security-scan` lives in security.yml and must be required separately.`
4. Tests (all read ci.yml as text; every new assertion is scoped to one extracted job block, never the whole file):
   - `tests/test_ci_parallel_suite.py`: replace `test_version_expression_is_four_versions_nightly_and_312_otherwise`
     with `test_macos_matrix_is_py312_only`: `block = _job_block("test")`; assert the line
     `        python-version: ['3.12']` is in it (regex `^        python-version: \['3\.12'\]$`, re.M) and `fromJSON(`
     is not. File stays under 200 lines.
   - `tests/test_ci_job_layout.py`: rename `test_ci_ok_accepts_only_a_skipped_test_job_on_push` to
     `test_ci_ok_accepts_only_the_listed_skips`. It already extracts and runs the real heredoc from ci.yml's `ci-ok`
     job with `bash -e -c` (keep that; never copy `ok` into the test). Keep its 9 rows (they include
     `("pull_request","test","skipped",1)`) and add 6: `("push","versions","skipped",0)`,
     `("pull_request","versions","skipped",0)`, `("schedule","versions","skipped",1)`,
     `("workflow_dispatch","versions","skipped",1)`, `("pull_request","versions","failure",1)`,
     `("schedule","versions","cancelled",1)`. In `test_ci_ok_waits_for_every_other_job` add
     `assert "versions" in needs`. Condense the row layout so the file stays under 200 lines.
     `test_ci_ok_is_green_only_when_every_job_succeeded` is unchanged and still passes (its `test` is success and
     `checks` is not in SKIP_OK).
   - New `tests/test_ci_versions_job.py` (at most 120 lines), importing `_job_block` and `_passes` from
     `test_ci_parallel_suite`; `V = _job_block("versions")`:
     (a) `V` has the line `    runs-on: ubuntu-latest` (regex, re.M) and no `runs-on:` line naming macos;
     (b) its matrix line is exactly `          python-version: ['3.9', '3.10', '3.13']`;
     (c) its `if:` line is exactly the one in step 2;
     (d) `parallel, serial = _passes("versions")` (that helper already asserts exactly one of each within the job
         block): `"-n auto --dist loadfile"` and `"pytest tests/ "` in parallel; serial has no `-n`; the serial step
         text in `V` carries `if: ${{ !cancelled() }}`;
     (e) versions in `V`'s matrix + the `test` block's `['3.12']` == {"3.9","3.10","3.12","3.13"}, and
         `_job_block("coverage")` still has `python-version: '3.12'`;
     (f) `V` contains `pip install --require-hashes -r tests/requirements.txt`, `apt-get install -y shellcheck`
         and `pip install ruff==0.16.5`, and the ruff pin string equals the one in `_job_block("test")`.
   - Existing guards must keep passing unchanged: every job has `timeout-minutes`, every checkout has
     `persist-credentials: false`, actions are SHA-pinned, `ci-ok` needs every other job, only `ci-ok` needs `test`.
5. Maintainer docs:
   - `.ai/ARCHITECTURE.md:32`: `7 CI jobs` -> `8 CI jobs`.
   - `.ai/ARCHITECTURE.md` section 8 CI bullet: `7 jobs` -> `8 jobs`; test matrix text becomes "macOS py3.12 in two
     parts on pull requests, nightly and manual runs, skipped on pushes to main; the Linux 3.12 suite is the
     coverage job"; add "versions (Linux py3.9/3.10/3.13, nightly and manual only)"; ci-ok text: "the macOS test job
     may be skipped on a push to main and the versions job on pushes and pull requests".
   - `.ai/DEPENDENCIES.md:13`: `` `ci.yml` (7 jobs) `` -> `` `ci.yml` (8 jobs) ``.

## Validation
```bash
cd /Users/omarmokhtar/IdeaProjects/claudekit-versions
V=/private/tmp/claude-501/s/540706034639/scratchpad/venv/bin/python   # has xdist + test deps
$V -m pytest tests/test_ci_parallel_suite.py tests/test_ci_job_layout.py tests/test_ci_workflow_gates.py tests/test_ci_versions_job.py -q
ruby -ryaml -e 'YAML.load_file(".github/workflows/ci.yml")'
wc -l tests/test_ci_parallel_suite.py tests/test_ci_job_layout.py tests/test_ci_versions_job.py   # each < 200
ruff check tests/ && python3 scripts/gen-docs.py --check && python3 scripts/check-context-floor.py --check && python3 scripts/gen-plan-index.py --check
```
Not run, on purpose: mypy, gen-registry, shellcheck (no Python source, agent/skill, or shell file changes).
After push, before asking for merge: `gh workflow run ci.yml --ref ci/versions-on-linux`, then confirm the 3 Linux
`versions` jobs and the 2 macOS 3.12 jobs pass and `ci-ok` is green.

## Rollback
Revert the PR commit; the matrix expression, the old `ok` and the 7-job docs return.
