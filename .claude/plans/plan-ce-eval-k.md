# Plan: forward `--k` from `ck eval` to run-evals

Tier: 3

Files: `src/claudekit/cli/main.py`, `tests/test_eval_cli_forwarding.py`, `CHANGELOG.md`, `.claude/plans/plan-ce-eval-k.md`, `.claude/plans/INDEX.md`

## Overview
`scripts/run-evals.py` accepts `--k` (pass@k sample size), but the `ck eval` parser and `cmd_eval` drop it, while the CHANGELOG says every flag is forwarded. Owner approved closing the gap (plan-ce-p9-prereg, Open decisions item 2).

## Implementation Steps
1. `main.py`: add `--k` (int, metavar N) to the `eval` parser; add `("--k", "k")` to the forwarding tuple in `cmd_eval`.
2. `tests/test_eval_cli_forwarding.py`: test that `ck eval --k 5` reaches the run-evals command as `--k 5`, and that omitting it forwards nothing.
3. `CHANGELOG.md`: one `[Unreleased]` line.
4. Regenerate `.claude/plans/INDEX.md`.

## Testing Strategy
Targeted: `tests/test_eval_cli_forwarding.py tests/test_cli*.py`.

## Rollback Plan
Revert the commit; no data or schema change.

## Risk Assessment
Low. Opt-in flag; no behaviour change without it.
