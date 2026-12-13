# Plan: CE follow-ups - hygiene nesting, silent `ck decide match`, worktree tests import their own src

**Status:** IMPLEMENTED 2026-12-14 (review APPROVED 92; Steps 1-3 done). Next step: PR.
**Tier:** 2 (one protected hook edit, owner-approved 2026-12-13, /Users/omarmokhtar/IdeaProjects/claudekit/.claude/plans/progress-chaosengine.md:29 (untracked, main checkout) Log line; one CLI fix; one test-harness fix)
**Branch:** ce/followups (worktree claudekit-ce-followups, from origin/main 975bb0f3)

Files: .claude/hooks/session-start.sh, src/claudekit/cli/main.py, tests/conftest.py, tests/test_decisions.py, tests/test_session_start_hygiene.py, tests/test_conftest_src_path.py, CHANGELOG.md, .ai/CHANGELOG_AI.md, .claude/plans/plan-ce-followups.md, .claude/plans/INDEX.md

## Goal

Fix three defects found during the ChaosEngine (CE) audit fixes:
1. `.claude/hooks/session-start.sh` section 3.5: the repo-hygiene block sits inside the graph check's `else` branch. So hygiene runs only when no `project-graph.json` exists. `bash -n` passes; the logic is wrong.
2. `ck decide match "merge main"` prints nothing with rc 0. Argparse binds the bare positional to `args.id`. The `match` branch of `cmd_decide` reads only `args.path` and `args.text`. Both are empty, so `decisions.match()` returns [] silently. `--text` works.
3. `/usr/bin/python3` imports `claudekit` from the editable install of the MAIN checkout. Tests run in any other worktree silently test main's `src/`, not the worktree's. This happened in P1, P3 and P9.

## Phase 0

- Search first: run `python3 .claude/operations/scripts/review-record.py rejections search "session-start hygiene decide match pythonpath"` and `knowledge-ledger.py search` with the same words. Name any hit in the PR body.
- No new dependency.
- No module-level mutable state: the conftest change runs inside `pytest_configure`.

## Step 1 - hygiene block out of the graph else-branch

- In `.claude/hooks/session-start.sh` section 3.5, close the graph `if/else` and the outer `if command -v python3 ... GRAPH_SCRIPT` before the `# --- repo hygiene` comment.
- Move the hygiene block to top level. Keep its own `[ -f "$HYG_SCRIPT" ]` guard, and add `command -v python3 >/dev/null 2>&1 &&` to that guard so behaviour without python stays silent.
- Remove the two stray `fi` lines after it. No other change in the file.
- Test, new `tests/test_session_start_hygiene.py`. Copy the fixture in `tests/test_session_start_brief.py:18-53`.
  - CK_ROOT comes from `CLAUDE_PROJECT_DIR` (session-start.sh:116), so set `CLAUDE_PROJECT_DIR=tmp_path`.
  - Stubs: `tmp_path/.claude/operations/scripts/repo-hygiene.py` (prints `HYG-RAN`), `.../project-graph.py` (exit 0 on `stale`), and `tmp_path/.claude/project-graph.json`.
  - Pop `CK_SESSION_START_BRIEF` and `CK_RAW_OUTPUT` from the env, because brief mode exits at :147-149.
  - Pipe a startup JSON on stdin with source `startup`. Do not use `compact`, which exits at :143-146.
  - Force `ECC_HOOK_PROFILE`. Assert that `HYG-RAN` is in stdout.
  - Before the fix this case fails. Check this by applying the test to origin/main.
  - Add a second case with no graph file: still `HYG-RAN`.
  - `bash -n` on the file must pass.

## Step 2 - `ck decide match` takes the positional text and never fails silently

- In `cmd_decide`, `match` branch only: `text = args.text or args.id or ""`.
- If both path and text are empty, `err("decide match: give --text/<text> or --path")` and return 1.
- Leave the argparse definition unchanged, so other subcommands that use `id` keep working.
- Tests in `tests/test_decisions.py`, using the existing tmp global-store pattern in that file:
  - (a) `match "merge main"` given as a positional prints a rule keyworded `merge`.
  - (b) `match` with no text or path exits 1 and prints to stderr.
  - (c) `match --text ...` behaves as before.

## Step 3 - tests import the checkout's own src

- In `tests/conftest.py` `pytest_configure`, compute `src = Path(__file__).resolve().parents[1] / "src"`.
  - Insert it at `sys.path[0]` if absent.
  - Prepend it to `os.environ["PYTHONPATH"]` (keep the existing value after `os.pathsep`), so subprocess `python -m claudekit` calls see it too.
  - Before the edit, grep tests/ for assertions on PYTHONPATH or on a cleaned env (`env={}` or `pop("PYTHONPATH")`).
    - Several tests set PYTHONPATH themselves (test_adapt, test_doctor_*). Keep them green.
    - If a test asserts the inherited value, stop and report.
  - Then, if `claudekit` is already in `sys.modules` from another path, drop it and its submodules (`claudekit` and `claudekit.*`) so the next import resolves to src. Keep the comment to one line explaining the editable-install trap.
- Test, new `tests/test_conftest_src_path.py`: assert `Path(claudekit.__file__).resolve()` is under this checkout's `src/`, and that `os.environ["PYTHONPATH"].split(os.pathsep)[0]` equals it.
  - From a non-main worktree, this test fails before Step 3.

## Docs

- One line each in CHANGELOG.md and .ai/CHANGELOG_AI.md, under Unreleased.
- Run `python3 scripts/gen-plan-index.py` after this plan's status changes.

## Validation

- Targeted: `/usr/bin/python3 -m pytest tests/test_session_start_hygiene.py tests/test_decisions.py tests/test_conftest_src_path.py tests/test_lint.py -q -p no:cacheprovider` from the worktree.
  - Also the existing session-start tests (grep `session-start` in tests/ for their names).
- `ruff check`, `mypy` (repo config), `bash -n .claude/hooks/session-start.sh`, `python3 scripts/gen-plan-index.py --check`.
- The main session runs the full suite once (G-035).

## Agreed rules checked

`ck decide match --text "session-start hook edit; ck decide CLI fix; tests conftest PYTHONPATH; worktree branch PR"` matched only G-027. It is met: this work runs as the session goal for the owner's request. These rules also apply:
- G-001/G-004: PR only, never merge main.
- G-035: one full suite, on the Pro.
- G-040: no module-level mutable state.

## Rollback

`git revert` the branch commit(s). The revert restores the exact prior nesting in the protected `.claude/hooks/session-start.sh`. No state, migration or settings change.

## Risks

- The sys.modules purge is safe because `pytest_configure` in conftest.py runs before any test module is collected or imported.
- Moving hygiene out changes which sessions see the hygiene line. It is intended (silent on a healthy repo) and bounded by `timeout 3`.
- Purging `claudekit` from sys.modules at configure time: if a plugin already imported it, objects can be stale. No pytest plugin here imports claudekit (pytest-timeout, pytest-cov; grep to confirm); if one does, stop and report.
