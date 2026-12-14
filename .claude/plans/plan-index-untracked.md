# Plan: stop committing the generated plan index

Tier: 3 (edits the CI workflow, deletes a tracked file)
Files: scripts/gen-plan-index.py, tests/test_plan_index.py, tests/test_request_shaping.py, tests/test_ci_job_layout.py, .github/workflows/ci.yml, .gitignore, CLAUDE.md, .ai/CHECKLISTS.md, CHANGELOG.md, .claude/plans/INDEX.md (delete), .claude/plans/plan-index-untracked.md

## Status / next step

- Status: awaiting review. Next step: Step 1.
- Step map: 1 generator, 2 tests, 3 CI, 4 ignore and delete, 5 docs and changelog.
- Owner request, 2026-12-14: "many conflicts" (every PR rewrites the index counts and rows, so each merge conflicts
  the other open PRs).

## Phase 0: design precheck

Model: `INDEX.md` is derived output of `Plan-Id:` trailers plus the archive folder. A committed copy adds no
information, only a shared hot line that every PR touches. The value sits in the generator (`scripts/gen-plan-index.py`),
which stays, and in its tests. Prior searches, run 2026-12-14:
`rejections search "plan index"` gives 16 matches; the ones read matched only on the word "plan".
`knowledge-ledger.py search "plan index"` gives 1 unrelated wontfix note. Today `--check` prints `OK ... (211 plans)`
and no slug is in both `plans/` and `plans/archive/`, so the new check starts green.

**Stop-and-ask check, result: no blocker.** Nothing reads the file. Greps over `src/`, `scripts/`, `.claude/hooks/`,
`.claude/operations/` find no reader. Nothing ships either: a real
`install.sh <dir> --full --yes` from this worktree (2026-12-14) receipted 310 files, none under `plans/`, and created
no `.claude/plans/`. So user projects and `ck update` are not affected.

## Scope

In: the index becomes a local gitignored file; CI keeps a derivation check; one-line doc updates.
Out: changelog-per-PR (sibling plan); parking `plans/INDEX.md` in `is_unmanaged` (it would change the kit-history
blob list); `Plan-Id:` trailer rules (unchanged).
Unchanged on purpose, each still true after the change: `.claude/commands/blueprint.md:92`,
`.claude/skills/blueprint/SKILL.md:170` and `.agents/skills/blueprint/SKILL.md:170` (user-project prompts that tell the
model to keep a hand-written list; no generator involved), `.claude/agents/_shared/implementer-reference.md:12` (still
excludes the name from file counts, harmless), `.claude/hooks/output_filter.py:70` and `output-filters.json:20`
(the command name still exists), `tests/test_output_filter.py:217` (same), `.claude/.claudekit-history.json:2713`
(generated from git history, the file existed in past releases), `.ai/CHANGELOG_AI.md`, `.ai/SESSION_STATE.md`,
`.ai/BACKLOG.md`, `.claude/reports/`, `.claude/plans/archive/` (history).

## CI decision

Keep the CI step, change what it asserts. With no committed file there is no drift to compare, but the generator
still has two ways to go wrong silently, and both turn "executed" plans into wrong states:
1. A shallow clone: no `Plan-Id:` trailers are visible, so every executed plan derives `open`.
2. The same slug in `plans/` and `plans/archive/`: one plan gets two rows and two states.
So `--check` now means "the plan tree derives cleanly": exit 1 on a shallow clone or a duplicate slug, exit 0 and write
nothing otherwise. `fetch-depth: 0` stays on the `checks` job: `gen-kit-history.py --check` in the same job also needs
full history, so the comment names both reasons. Not added: failing on a `Plan-Id:` trailer with no plan file
(deleted plans legitimately leave trailers behind; no way to prove it green without running it).

## Step 1: `scripts/gen-plan-index.py`

1. Docstring :1-22 and header text :100-115: the index is a local, gitignored file, never commit it; `--check`
   validates derivation and writes nothing. Reword the `tracked_paths` docstring (:40-56) "COMMITTED artifact gated in
   CI" and the comment at :141-142 to "a local index lists only plans the repo holds, not scratch drafts". Behaviour of
   `tracked_paths`, `is_tracked`, `filtering_engaged` stays.
2. Add `is_shallow()`: `git -C ROOT rev-parse --is-shallow-repository` prints `true`; False on any error (fails open,
   as in a user project that is not a repo).
3. Add `duplicate_slugs(plans)`: slugs (via `slug_of`) that occur more than once in `plan_files()`.
4. Delete `parse_rows` (:185-190) and the drift report in `main` (:200-214). New `--check`: build, then print
   `OK: N plans derive cleanly.` and return 0; or print to stderr `ERROR: shallow clone, Plan-Id: trailers are not
   visible; fetch full history` / `ERROR: plan slug in both plans/ and plans/archive/: <slug>` and return 1.
5. The default run writes `INDEX_PATH` as before; on a shallow clone it also warns on stderr, still rc 0.
Done when: `python3 scripts/gen-plan-index.py --check` prints OK on this tree, and the file stays under 300 lines.

## Step 2: tests

`tests/test_plan_index.py`:
- Replace `test_check_reds_when_index_is_stale_and_greens_after_regen` and `test_check_reds_on_a_hand_edited_index`
  (staleness no longer exists) with four tests, using the existing `tree`, `run`, `git`, `commit_with_trailer`:
  a. `--check` passes on a tree with no `INDEX.md` and does not create one.
  b. `--check` passes with a garbage `INDEX.md` present (the file is not an input).
  c. `--check` returns 1 naming the slug when `archive/plan-fixture-plan.md` copies the active plan.
  d. `--check` returns 1 and says "shallow" in a `git clone --depth 1 file://...` of a two-commit tree whose first
     commit adds `scripts/gen-plan-index.py` and the plan; default run there returns 0.
- Keep the state, archive and untracked tests as they are. Fix the module docstring wording "committed index".
`tests/test_request_shaping.py` :109-131: shorten the docstring (no "stale INDEX.md", no "CI jobs"); keep the shallow
skip and the assert. `tests/test_ci_job_layout.py` :32-33: new step name (Step 3), same `run:` line.

Mutation proofs (each recorded in the commit message, restored after):
- Restore the old compare (`new_text == old_text`) in `--check` -> tests a and b go red.
- Delete the duplicate-slug branch -> test c goes red.
- Make `is_shallow()` return False -> test d goes red.
- Delete the "Plan lifecycle" step from `ci.yml` -> `test_ci_job_layout.py` goes red (the existing mechanism).

## Step 3: `.github/workflows/ci.yml`

`checks` job, step "Plan lifecycle index matches derived state" (~:201): rename to "Plan tree derives a lifecycle state
(full history, no duplicate slugs)"; the `run:` line is unchanged. Comment at :162-164: replace "derives `executed` from
`Plan-Id:` commit trailers, so a shallow clone would quietly derive `approved` instead" with "`gen-plan-index.py --check`
fails on a shallow clone, and `gen-kit-history.py` walks the release history". The `fetch-depth: 0` lines at :52, :90
and :168 stay (:52 names `test_kit_update_e2e`; :90 is another job, left alone).

## Step 4: ignore and delete

`.gitignore`, under `# ClaudeKit`: add `/.claude/plans/INDEX.md` with a one-line reason. Delete the tracked file:
`git rm .claude/plans/INDEX.md` (`(delete)` is in `Files:`, 1 of the allowed 3). Regenerate locally with
`python3 scripts/gen-plan-index.py`; `git status` must stay clean afterwards.

## Step 5: docs and changelog

- `CLAUDE.md:23` only: `python3 scripts/gen-plan-index.py --check # post-commit` -> `... --check # plan tree`
  (same length, the file counts x4 against the context floor).
- `.ai/CHECKLISTS.md:10`: "clean (plan-lifecycle index drift)" -> "clean (plan tree derives; index is local, gitignored)".
- `CHANGELOG.md` `[Unreleased]` `### Changed`: one line: the plan index is no longer committed; `python3 scripts/gen-plan-index.py` writes it locally. If the sibling plan has removed `[Unreleased]`
  by then, use its mechanism and report the path: it will not be in `Files:`, so a one-line addendum is needed.

## Validation (all from the worktree)

```bash
python3 scripts/gen-plan-index.py --check
python3 -m pytest tests/test_plan_index.py tests/test_request_shaping.py tests/test_ci_job_layout.py tests/test_output_filter.py tests/test_kit_update_e2e.py tests/test_kit_history.py -q
ruff check src/ tests/ scripts/ .claude/operations/scripts/ && mypy
python3 scripts/check-context-floor.py --check && python3 scripts/gen-docs.py --check && python3 scripts/gen-kit-history.py --check
python3 scripts/gen-plan-index.py && git status --short   # INDEX.md not listed
git check-ignore -v .claude/plans/INDEX.md
python3 -m pytest tests/ -q   # once, at the end
```

## Rollback

`git revert` the commit: restores `INDEX.md`, the old `--check` and the CI step. Then run
`python3 scripts/gen-plan-index.py` and commit the refresh. No data or schema is touched.

## Risks

- **Open PRs #136, #137, #138, #139, #141, #142 change `INDEX.md`.** Each gets one modify/delete conflict after this
  merges. Resolve with (merge flow; the plan file's own `Files:` line may still name the path, which is harmless):
  ```bash
  git fetch origin && git merge origin/main     # stops: deleted by them: .claude/plans/INDEX.md
  git rm .claude/plans/INDEX.md && git commit --no-edit
  python3 scripts/gen-plan-index.py             # local copy, ignored
  ```
  Rebase flow: `git rm .claude/plans/INDEX.md && GIT_EDITOR=true git rebase --continue`, repeated per commit that
  touched the file. After that the PR no longer touches the file, so this is the last such conflict.
- A developer with a locally modified `INDEX.md` gets "local changes would be overwritten" on the pull that carries
  the deletion: run `git checkout -- .claude/plans/INDEX.md` first, then regenerate.
- `CHANGELOG.md` overlap with the sibling changelog-per-PR plan: one line, resolved at rebase.
- `CLAUDE.md` overlap: line 23 only. Context floor re-checked in Validation.
- GOD-NODE check (`project-graph.py`) not run in this session: UNVERIFIED. The edited files are a leaf script,
  its tests, CI and docs.

## Agreed rules checked

`ck decide match --path .claude/plans/INDEX.md --text "delete committed plan index, gitignore, ci"` (2026-12-14) returns G-040
and G-003. G-003 (never delete files not merged into main): `INDEX.md` is in main and can be regenerated, so deleting it is
allowed. G-040: existing repo; lint, type check and CI stay wired, no module-level mutable state is added. G-001 and G-004
hold: this ends as a PR the owner merges.
Nothing in this plan supersedes a rule.

## Code quality

Generator stays one job per function, under 300 lines, stdlib only, py3.9. No module-level mutable state is added:
the existing `_TRACKED` cache is untouched and `is_shallow()` is a plain function.
