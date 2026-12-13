# Plan: P2 CI gates (blocking security scan, concurrency group, ceiling-raise gate)

Status: review fixes folded (91 APPROVED; bandit baseline always created, `-b` conditional, advisory items applied). Next step: Step 1 (run bandit/safety locally). Steps 3-4 can run in parallel with 1-2 (G-036).
Tier: 3 (CI workflows that gate merges, a new gate script, a security baseline file)

Files: .github/workflows/security.yml, .github/workflows/ci.yml, scripts/check-ceiling-raise.py (NEW), tests/test_ceiling_raise.py (NEW), tests/test_ceiling_raise_base.py (NEW), tests/ceiling_raise_helpers.py (NEW), tests/test_ci_workflow_gates.py (NEW), .bandit-baseline.json (NEW, always created in Step 1; an empty-results baseline is valid), CHANGELOG.md, .ai/SESSION_STATE.md, .ai/CHANGELOG_AI.md, .claude/plans/plan-ce-p2-ci.md

## Goal
CI fails on security findings instead of swallowing them, stale PR runs are cancelled, and a PR cannot raise a ratchet or budget ceiling without a visible, named marker.

## Agreed rules checked
`ck decide match` could not be run (this planner has no Bash); the injected rules were read. G-036 (independent work parallel): touched, Steps 1-2 and 3-4 are independent. G-040 (clean shape: files over ~300 lines / tests over 200 lines split, one helper for repeated checks): touched, the script stays under 300 lines, tests are split into two files over one helper module. G-041, G-042, G-034: not touched. Implementer: run `ck decide match` on the Files list before editing.

## Phase 0 design precheck
Model: a "ceiling" is any number the repo promises not to exceed (or a floor it promises not to drop under) that a PR can edit in the same diff that needs it, so the gate passes by construction. Nothing compares them against the PR base. The value sits in files this plan covers: the gate script, ci.yml, security.yml and the registered ceiling files below. Ownership/data model: ceilings live in four places (verified), not in `scripts/check-*.py`:
1. `.claude/lint-baseline.json`: `command_lines` {command: max lines}, `new_command_budget` (40), `skill_agent_waivers` (a waiver added = ratchet loosened). Consumed by `src/claudekit/lint.py:185-247`.
2. `src/claudekit/context_floor.py:39-45` `BUDGETS` dict (five int budgets; `scripts/check-context-floor.py:65` re-exports it, so the script itself holds no number).
3. `src/claudekit/lint.py:34` `NEW_COMMAND_BUDGET = 40` (a Python constant; mirrored in the baseline JSON).
4. `.github/workflows/ci.yml:112` `--cov-fail-under=85` (a FLOOR: lowering it is the raise).
5. New: `.bandit-baseline.json` (bandit's accepted-findings list; growing it is a raise). Always created by Step 1, so the registry entry is never orphaned.
`grep -rn baseline scripts/ .github/` finds only the differential gates' git-ref baselines (`check-*-differential.py`), not ceiling files. The differentials take `--baseline auto` = merge-base with main (`check-protected-differential.py:160-167`); this plan reuses that resolution and the same `--require-baseline` / "baseline resolves to HEAD" semantics so the new gate cannot silently skip.

Phase 0 evidence (chaosengine audit that motivated P2): `/Users/omarmokhtar/IdeaProjects/claudekit/.claude/plans/phase0-chaosengine-2026-12-13.txt`.
Prior-search: `review-record.py rejections search` / `knowledge-ledger.py search` were not run (no Bash). UNVERIFIED: implementer runs both with keywords `ci gate security baseline ceiling` before Step 1 and records hits in the Risk section.

## Steps

### Step 1: measure current bandit and safety findings locally
File: `.bandit-baseline.json` (NEW, always written, even with zero residue)
Action: run, decide, record
Details:
- In a scratch venv: `pip install bandit safety` (record the exact versions; they get pinned in Step 2). From the repo root run exactly what CI runs: `bandit -r .claude/operations/scripts/ src/ -f json -o /tmp/bandit.json; echo $?` (bandit exits 1 on any finding) and `safety check --json; echo $?`.
- Bandit: count by severity. Decision rule (open decision 1, default shown): fix nothing in Step 1 (source edits in `src/` and `.claude/operations/scripts/` are Tier 3 and are not in the frozen `Files:` list). If findings are few (<= ~10) and all LOW, the gate runs unfiltered; otherwise gate on MEDIUM+ (`-ll`). Either way ALWAYS write `.bandit-baseline.json` (with zero residue it holds an empty `results` list, which bandit accepts) with `bandit -r .claude/operations/scripts/ src/ [-ll] -f json -o .bandit-baseline.json` and run `bandit ... -b .bandit-baseline.json` to confirm exit 0. The reviewer reads the baseline's `results[].test_id/filename/issue_text` once; each entry that is a real defect (not subprocess-by-design B404/B603/B607, assert B101) becomes a ticket in `.ai/BACKLOG.md` instead of a silent accept (add that file to `Files:` by plan amendment only if tickets are needed; otherwise list them in the report).
- Safety vs pip-audit is a stated owner decision (open decision 2), settled here before security.yml is touched. Recommendation: `pip-audit -r tests/requirements.txt` (maintained, no login, scans the project's pinned deps), used only if `safety check -r tests/requirements.txt` fails the try below. Also confirm with the owner that the security scan is not a required status check, since an advisory-DB outage fails it. Detail: UNVERIFIED how `safety check` behaves today (it is deprecated in favour of `safety scan`, which needs an account, and today CI scans the runner's own environment, i.e. bandit/safety's dependencies, not this project). The project has zero runtime deps; the pinned, hashed test deps are `tests/requirements.txt`. Try `safety check -r tests/requirements.txt` locally. If it works without login, use it. If it needs login or is unusable, fall back to `pip-audit -r tests/requirements.txt` (open decision 2). Any real vulnerability it reports: bump the pin in `tests/requirements.txt` is OUT of this plan's `Files:`; record it and either add a documented ignore id (`--ignore <id>`, with a one-line reason and expiry in the workflow comment) or stop and amend the plan.
Done when: both commands' exit codes, finding counts and chosen invocations are written in the plan's Status block; bandit with the chosen flags exits 0 locally. (~15 min)

### Step 2: make security.yml block
File: `.github/workflows/security.yml` (49 lines)
Action: edit
Details:
- Line 26 `run: pip install bandit safety`: pin to the Step 1 versions (`bandit==X safety==Y`), unpinned tools redden CI on release day.
- Line 29 `... -o bandit-report.json || true`: remove `|| true`; add `-ll` if chosen in Step 1, and pass `-b .bandit-baseline.json` ONLY when the file exists: in the run script `BASELINE=""; if [ -f .bandit-baseline.json ]; then BASELINE="-b .bandit-baseline.json"; fi` then `bandit ... $BASELINE` (use `if`, not `[ ] &&`, so `bash -e` is not tripped). Keep `-o bandit-report.json` so the artifact still exists.
- Line 32 `safety check --json --output safety-report.json 2>/dev/null || true`: replace with the Step 1 invocation, no `|| true`, and drop `2>/dev/null` (it hid every tool error; an unreachable vulnerability DB must show in the log).
- Line 34 `Upload security reports`: add `if: always()`. Without it a failing scan step skips the upload and the failure leaves no report.
- Leave the shellcheck step (lines 42-48) alone.
Done when: `grep -n '|| true' .github/workflows/security.yml` prints nothing and the upload step carries `if: always()`. (~10 min)

### Step 3: write the ceiling-raise gate
File: `scripts/check-ceiling-raise.py` (NEW, stdlib only, py3.9-safe, `from __future__ import annotations`, < 300 lines, mode 0755 like siblings)
Action: create
Details:
- CLI: `--base <ref|auto>` (default `auto`, same resolution as `check-protected-differential.py:160-174`: `merge-base origin/main HEAD`, then `main`), `--require-baseline`, `--root <dir>` (tests), `--self-check` (parse every registered file in the working tree; exit 1 if one is missing or unparseable, no git needed).
- One `REGISTRY` tuple of specs, each `(path, extractor, direction)`; direction `ceiling` (higher = raise) or `floor` (lower = raise). Extractors return `{key: number-or-set-member}`:
  - `json_map(path, keys)`: `.claude/lint-baseline.json` -> `command_lines.<cmd>` ints, `new_command_budget`, and `skill_agent_waivers` as a set (added member = raise).
  - `py_literal(path, names)`: parse with `ast` (never import/exec): `src/claudekit/context_floor.py` `BUDGETS` (dict of int) and `src/claudekit/lint.py` `NEW_COMMAND_BUDGET` (int).
  - `regex_int(path, pattern)`: `.github/workflows/ci.yml` `--cov-fail-under=(\d+)` as a `floor`.
  - `json_list_len(path, key)`: `.bandit-baseline.json` `results` length (a grown baseline = raise); registered only if the file exists at HEAD or base.
- Validate `--base` first: reject a value starting with `-` and run `git rev-parse --verify --quiet <base>^{commit}`; on failure treat as unresolvable base (SKIP / rc per `--require-baseline`) and never pass the raw value to `git show`/`git log`.
- Per file: read base via `git show <base>:<path>` (subprocess, list args, no shell). Rules, each a named failure line `FAIL <path> <key>: <old> -> <new>`:
  - key rises (or floor drops, or waiver added) -> violation;
  - key present at base, absent at HEAD -> violation ("ceiling removed");
  - file at base, absent at HEAD -> violation ("ceiling file deleted");
  - key new at HEAD, or file new at HEAD -> not a raise (a new command over `new_command_budget` is already `ck lint`'s job);
  - file absent at base and HEAD -> fine; unparseable at base -> SKIP that file with a printed warning, unparseable at HEAD -> violation (fail loud, not open).
- Marker (open decision 3): a violation for file F is allowed iff some commit in `base..HEAD` (`git log --format=%B base..HEAD`) has a trailer line matching `^Ceiling-Raise:[ \t]+<re.escape(F)>[ \t]+(\S.*)$` (the path is always passed through `re.escape`, never interpolated raw) with a non-empty reason. A marker for a different file, an empty reason, or a commit at/before base does not count. Allowed raises print `ALLOWED <path> <key>: <old> -> <new> (reason: ...)` so the log shows every approved raise.
- Base unresolvable or equal to HEAD: print `SKIP: ...` and return 1 only with `--require-baseline`, else 0 (identical to the siblings; avoids the pass-forever trap documented at `ci.yml:79-86`).
- Exit 0 clean/allowed, 1 on any violation or hard error. Docstring states the honest limit: the gate lives in the PR it checks, so a PR can edit it; a marker is self-grantable; the real owner sign-off is branch protection / CODEOWNERS on these paths (hard rule 6 framing: a speed bump, not a sandbox).
Done when: `python3 scripts/check-ceiling-raise.py --self-check` exits 0 on this tree and `python3 scripts/check-ceiling-raise.py --base auto --require-baseline` exits 0 on this branch. (~25 min)

### Step 4: behavioral tests for the gate
Files: `tests/ceiling_raise_helpers.py` (NEW), `tests/test_ceiling_raise.py` (NEW, <= 200 lines), `tests/test_ceiling_raise_base.py` (NEW, <= 200 lines)
Action: create
Details: model on `tests/test_rule_owners.py:12-31` (run the real script via `subprocess` with `--root <tmp>`; real git, no mocks).
- Helper: `make_repo(tmp_path)` does `git init`, sets `user.name/user.email` and `commit.gpgsign=false` via `-c`, plants the registered files with known values, commits as the base, returns `(root, base_sha)`; `commit(root, files, message)`; `run_gate(root, base, *args)`.
- `test_ceiling_raise.py` (rule cases): no change passes; `command_lines` value raised fails naming file and key; lowered passes; new command key passes; `new_command_budget` raised fails; waiver added fails; `BUDGETS` int raised fails (parsed by `ast`, assert a planted `exec`-bait payload in the file is not executed); budget key removed fails; `--cov-fail-under` lowered fails and raised passes; ceiling file deleted fails; unparseable HEAD file fails; `--self-check` passes on the real repo (`REPO` root) and fails on a tree missing a registered file.
- `test_ceiling_raise_base.py` (marker and base cases): a trailer `Ceiling-Raise: <file> <reason>` in a branch commit turns the failure into `ALLOWED` rc 0 and prints the reason; empty reason fails; trailer naming a different file fails; a path with regex metacharacters (e.g. `a+b.json`) matches only its literal trailer; `--base --upload-pack=x` and a nonexistent ref are rejected without running git on them; trailer in a commit at/before base does not count; unresolvable base with and without `--require-baseline` (rc 1 / rc 0); base == HEAD with and without `--require-baseline`; `--base auto` resolves through `origin/main` in a repo with a bare remote.
Done when: `python3 -m pytest tests/test_ceiling_raise.py tests/test_ceiling_raise_base.py -q` is green and each rule case was seen failing first against a gate stub that always returns 0 (prove the tests bind). (~25 min)

### Step 5: ci.yml concurrency group and ceiling step
File: `.github/workflows/ci.yml` (200+ lines; edit by line, read with `offset/limit<=200`)
Action: edit
Details:
- After `permissions:` (lines 9-10) and before `jobs:` (line 12) insert:
  ```
  concurrency:
    group: ci-${{ github.workflow }}-${{ github.event.pull_request.number || github.ref }}
    cancel-in-progress: ${{ github.event_name == 'pull_request' }}
  ```
  Pushes to main keep their own ref group and are never cancelled by this expression (note: GitHub still replaces a *pending* run with a newer one in the same group even with cancel-in-progress false; acceptable, main re-runs on the next push).
- In the `coverage` job (full history, PR-only differential gates at lines 79-101) add one step after line 101 (`check-fileguard-differential.py` step), in the same style:
  ```
  # A PR may not raise a ratchet/budget ceiling (or lower a floor) without a
  # `Ceiling-Raise: <file> <reason>` trailer on one of its commits.
  - name: No ceiling may rise without a named marker
    if: github.event_name == 'pull_request'
    run: python3 scripts/check-ceiling-raise.py --base auto --require-baseline
  ```
- Collision risk: branch `harness/main-ci-fix` may also edit `ci.yml`. This plan touches two separate hunks (an insert at lines 11-12 and an insert after line 101), no existing line is modified, so a textual conflict is only likely if the other branch edits the same neighbours (the `permissions` block or the three differential steps). Whoever merges second rebases and re-runs Step 6; do not both land without checking `git diff origin/main -- .github/workflows/ci.yml`.
Done when: `grep -n 'concurrency\|cancel-in-progress\|check-ceiling-raise' .github/workflows/ci.yml` shows all three, and the file still parses (`python3 -c "import yaml"` is not available as a dependency; use the Step 6 test instead). (~10 min)

### Step 6: workflow assertions
File: `tests/test_ci_workflow_gates.py` (NEW, <= 200 lines)
Action: create
Details: text-level asserts in the style of `tests/test_delivery_contract_smoke.py:190-195` (no YAML library): ci.yml has a top-level `concurrency:` block whose `cancel-in-progress` expression references `pull_request` (and is not the literal `true`); the ceiling step is gated `if: github.event_name == 'pull_request'` and carries `--require-baseline`, in the `coverage` job (full-history checkout); security.yml contains no `|| true` and no `2>/dev/null` on the scan commands, the tools are version-pinned, and the upload step has `if: always()`; the `-b .bandit-baseline.json` flag is guarded by an `[ -f .bandit-baseline.json ]` test in security.yml and `.bandit-baseline.json` exists in the repo (flag and file agree); every path in the gate's `REGISTRY` exists in the repo (rename of a ceiling file breaks this test, not CI silently).
Done when: `python3 -m pytest tests/test_ci_workflow_gates.py -q` green. (~15 min)

### Step 7: docs
Files: `CHANGELOG.md`, `.ai/SESSION_STATE.md`, `.ai/CHANGELOG_AI.md`
Action: edit
Details: `CHANGELOG.md` `## [Unreleased]` (line 13): new `### CI gates` section with three bullets: security scan now fails the job (bandit with reviewed `.bandit-baseline.json`, safety/pip-audit on `tests/requirements.txt`, tools pinned); CI concurrency group cancels superseded PR runs only; `scripts/check-ceiling-raise.py` fails a PR that raises a lint-baseline/context-floor/budget ceiling or lowers the coverage floor without a `Ceiling-Raise: <file> <reason>` commit trailer (and lists the registered files). Add a CHANGELOG note: sibling packages that land after this (e.g. p11-test-depth) and raise a registered budget need a `Ceiling-Raise: <file> <reason>` trailer on one of their commits; merge order matters, so a package that raises a ceiling should merge after, or add the trailer before, this gate. One short entry each in SESSION_STATE and CHANGELOG_AI. Counts are generator-owned: do not hand-edit.
Done when: `python3 scripts/gen-docs.py --check` exits 0. (~5 min)

## Testing strategy
Behavioral: the gate is run as a subprocess against real temp git repos (Step 4), every rule shown failing against an always-pass stub first. Workflow files are asserted textually (Step 6). End-to-end proof: after the PR is opened, push a throwaway commit that raises `new_command_budget` and confirm the new step goes red, then add the trailer and confirm it goes green with an `ALLOWED` line; push a commit with a planted bandit finding and confirm `security-scan` goes red. UNVERIFIED until CI runs.

## Validation commands
`python3 -m pytest tests/test_ceiling_raise.py tests/test_ceiling_raise_base.py tests/test_ci_workflow_gates.py -q` · `python3 scripts/check-ceiling-raise.py --self-check` · `python3 scripts/check-ceiling-raise.py --base auto --require-baseline` · `ruff check scripts/ tests/` · `mypy` · `python3 scripts/gen-docs.py --check` · `python3 scripts/gen-plan-index.py --check` (post-commit) · `shellcheck install.sh .claude/hooks/*.sh` · `python3 -m pytest tests/ -q` once at the end (the repo DoD).

## Rollback plan
Every change is a plain file edit on branch `ce/p2-ci`: `git revert` the commit(s). Emergency without a revert: re-add `|| true` to the two scan lines in `security.yml` (the exact pre-change state) and remove the `check-ceiling-raise` step from `ci.yml`; the concurrency block is independent and harmless to keep. The script and baseline are additive files with no consumer besides the workflow step.

## Risk assessment
- ci.yml collision with `harness/main-ci-fix`: see Step 5; additive hunks, rebase second, re-run Step 6. Medium likelihood, low impact.
- Day-one red: bandit/safety were never failing; Step 1 is the mitigation (baseline or ignore ids) and is a hard prerequisite to Step 2. If Step 1 shows many real MEDIUM+ findings in Tier 3 source, stop and ask: fixing them needs a plan amendment (frozen `Files:` list).
- External-DB flake: a blocking vulnerability scan fails when the advisory service is down. Accepted; the artifact and un-silenced stderr make it diagnosable; rerun clears it. Decision 2 can move it to a non-required check.
- Self-grantable marker and in-PR gate: a PR author can write the trailer or edit the script. The gate converts a silent raise into a visible, greppable, named one; true owner sign-off needs CODEOWNERS/branch protection (not in this plan; owner-only setting).
- Registry completeness: only the five registered ceilings are covered; a ceiling added later (e.g. thresholds in `scripts/check-validator-vs-bash.py`, whose ratio limits were not located as editable constants: UNVERIFIED) is uncovered until registered. Step 6's registry-exists test guards renames, not omissions.
- Protected paths: `.github/workflows/*` may be file-guard/plan-gate protected; it is named in `Files:` so plan-gate allows it, but if file-guard blocks the edit, hand the owner the exact `! <command>` (never bypass hooks).
- Pre-existing tests read ci.yml (`tests/test_fleet_skill_phase_a.py:573`, `tests/test_delivery_contract_smoke.py:190`); the new hunks do not touch the lines they assert.
- Fork PRs: no secrets needed; `fetch-depth: 0` in the `coverage` job already provides the merge-base.

## Open decisions (owner)
1. Bandit scope: all severities with baseline, or MEDIUM+ (`-ll`) with baseline (default: decided by Step 1 counts as written).
2. Safety: keep `safety check -r tests/requirements.txt`, or switch to `pip-audit`; blocking on PR and push, or only on schedule/main.
3. Marker form: commit trailer `Ceiling-Raise: <file> <reason>` (default) vs PR label (not visible to git, so not checkable by a stdlib script).
4. Also add the same `concurrency` block to `security.yml` (not requested; it has a weekly `schedule` trigger and would need the same expression).

## Code quality
G-040: script < 300 lines with a single registry plus one `_git()` helper; test files <= 200 lines each over one shared helper; stdlib only, bash-free, py3.9 syntax; no module-level mutable state (REGISTRY is an immutable tuple); lint covers `scripts/` and `tests/` (`ci.yml:124`).
