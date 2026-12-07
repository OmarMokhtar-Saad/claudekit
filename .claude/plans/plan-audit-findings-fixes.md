# Plan: fix audit findings (git floor, install.sh traps, temp-file leak, ruff)

Tier: 3
Domain skills: none matched

## Status / next step

- Status: drafted, not reviewed. Nothing edited.
- Next step: `/review`, then owner approval, then `/implement` (Steps 1-4, one commit each).
- Step -> line map: Step 1 (git floor) · Step 2 (install.sh traps) · Step 3 (temp-file cleanup) · Step 4 (ruff).
- Open owner decisions:
  1. Is `ruff format` the project's formatter? Step 4b rewrites 21 src files, including `command_validator.py` and `path_guard.py` (security). Drop 4b if not.
  2. Out of scope, owner-gated: stale `.ai/BACKLOG.md` (v2.1.0 vs 3.2.1), security contact domain.

Files:
- CONTRIBUTING.md
- tests/_worktree_fixtures.py
- tests/test_worktree_reap.py
- install.sh
- evals/fixtures/calc/tests/test_basic.py
- CHANGELOG.md
- src/claudekit/adapt.py
- src/claudekit/cli/fleet.py
- src/claudekit/cli/flow.py
- src/claudekit/cli/main.py
- src/claudekit/context_floor.py
- src/claudekit/decisions.py
- src/claudekit/decisions_backfill.py
- src/claudekit/enforcement/__init__.py
- src/claudekit/enforcement/decisions.py
- src/claudekit/enforcement/eventlog.py
- src/claudekit/enforcement/otel_export.py
- src/claudekit/enforcement/spill.py
- src/claudekit/lint.py
- src/claudekit/mcp.py
- src/claudekit/memory.py
- src/claudekit/profiles.py
- src/claudekit/security/command_validator.py
- src/claudekit/security/path_guard.py
- src/claudekit/skill_fit.py
- src/claudekit/skill_roles.py
- src/claudekit/skills.py

## Overview

Fixes four confirmed findings from the audit. Tier 3 because the file count is 27 (>15) and Step 4b touches `src/claudekit/security/`. Riskiest step: 4b (mechanical but wide). Approach: four independent steps, one conventional commit each.

## Implementation steps

1. **Git floor (finding 1).**
   - `tests/_worktree_fixtures.py`: add `requires_merge_tree = pytest.mark.skipif(...)` using a feature probe (`git merge-tree --write-tree HEAD HEAD` in a temp repo succeeds), not version parsing.
   - `tests/test_worktree_reap.py`: apply it to the tests calling `merge_squash` (lines ~43, 57, 66, 95, 105, 119). Implementer confirms the exact set by running them with the probe forced false.
   - `CONTRIBUTING.md`: under Development Setup, state git >= 2.38 is needed for the worktree reap tests; they skip on older git.
2. **Signals (finding 2).** `install.sh:143`: keep `trap '_cleanup_on_failure' ERR`; add `trap '_cleanup_on_failure; exit 130' INT` and `trap '_cleanup_on_failure; exit 143' TERM`. A bare multi-signal trap would let the script continue after Ctrl-C, so the handlers must exit. Bash 3.2 safe.
3. **Temp-file leak (finding 3).**
   - Extract `_cleanup_temp_files` (rm -f `CK_SKIP_*` and `CK_KEEP_*` incl. `.history`); call it from `_cleanup_on_failure`.
   - At `install.sh:802`, replace `trap - ERR` with `trap '_cleanup_temp_files' ERR` so post-swap failures still clean temp files and never touch the swapped-in `.claude`. Keep the final `trap - ERR` (~1015) after the success `rm -f` (~931).
4. **Lint (finding 4).**
   - 4a: `ruff check --fix evals/fixtures/calc/tests/test_basic.py` (3 fixable errors).
   - 4b: `ruff format src/` (21 files, whitespace-only; verify with a diff that only formatting changed).
5. `CHANGELOG.md` `[Unreleased]`: one line per user-visible change (install.sh signals/cleanup, contributor git floor).

## Agreed rules checked

`ck` is not installed in this session, so `ck decide match` could not run. Hard rules checked by hand: no hook/settings edits (rule 1 satisfied by this plan); no counts edited (rule 8); no new dependencies; bash 3.2 kept. Re-run `ck decide match` before `/review`.

## Validation commands

```bash
python3 -m pytest tests/ -q
ruff check src/ tests/ scripts/ .claude/operations/scripts/ evals/fixtures/calc/tests/
ruff format --check src/
mypy
shellcheck install.sh .claude/hooks/*.sh
python3 scripts/gen-docs.py --check
# behavioral: run install.sh into a temp dir, send SIGINT mid-run, assert no .claude.staging.* or ck-keep.* left
```

## Rollback plan

One commit per step; `git revert <sha>` of the offending step. install.sh never touches the live `.claude` before the atomic swap, so a bad trap change cannot lose user data.

## Risk assessment

- Step 2/3 (medium): trap semantics differ across bash 3.2/5. Mitigate with a regression test that signals a real install run.
- Step 4b (low risk, wide): formatting only; the full suite and mypy prove behavior is unchanged. Security files are in the diff, so review must read that part.
- Step 1 (low): skip hides real failures if the probe is wrong. Mitigate by probing the exact command the code uses.
