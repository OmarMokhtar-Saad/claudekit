# Plan: read the whole claude command line when resolving the session model

Tier: 3 (edits a hook)
Files: .claude/hooks/session-model.py, tests/test_delegation_layer.py, CHANGELOG.md, .claude/plans/plan-session-model-wide-ps.md, .claude/plans/INDEX.md

## Status / next step

- Status: awaiting review. Next step: Step 1.
- Step map: 1 test, 2 hook, 3 changelog + index.
- Open owner decisions: none.

## Overview

Goal: `session-model.py` finds `--model` on the claude process whatever the terminal width is, and the Linux
test and coverage jobs on `main` go green again.

`_from_argv` (`.claude/hooks/session-model.py:26-40`) runs `ps -o args= -p PID`. On Linux, procps `ps` cuts
each line to `COLUMNS` when that variable is set, even when its output is a pipe. A claude command line longer
than that loses `--model`, so the hook falls through to the environment and settings and can record the wrong
model. pytest-xdist workers run with `COLUMNS=80`, so the suite has failed on this since #115 made it parallel:
`test_ledger_reads_model_from_the_claude_process_argv`. A throwaway Linux run (49207812019) showed the cut
line with `COLUMNS=80`, and the whole line with `ps -ww`.

Non-goals: `.claude/hooks/reflection.py:715` reads only `ppid=`, which is never that wide. Bandit's B613
finding on `main` is fixed by PR #119.

## Alternatives considered

- **Drop `COLUMNS` from the environment passed to `ps`.** Works, but needs an environment copy; `-ww` is the
  documented way to ask for unlimited width, and macOS `ps` takes it too.
- **Mark the test `serial`.** Makes CI green and leaves the bug in the hook.

## Steps

### Step 1 - `tests/test_delegation_layer.py`
Parametrize `test_ledger_reads_model_from_the_claude_process_argv` over `columns` = `"80"` and `None`:
- `"80"`: `monkeypatch.setenv("COLUMNS", "80")`; `None`: `monkeypatch.delenv("COLUMNS", raising=False)`.
  `_run` copies `os.environ`, so the hook and its `ps` inherit the value.
- The sleeper's argv gets one 200-character filler argument (`"x" * 200`) before `--model`, so the model is
  past column 80 however short the interpreter path is.
- Assertions do not change.

### Step 2 - `.claude/hooks/session-model.py:30`
The command becomes `["ps", "-ww", "-o", "args=", "-p", str(pid)]`. Add a one-line comment above it: Linux `ps`
cuts lines to `COLUMNS` without `-ww`.

### Step 3 - changelog and index
- `CHANGELOG.md`, under `## [Unreleased]`: a new `### Session model ledger` heading with one bullet saying
  that the hook now reads the whole command line, so `--model` is found when `COLUMNS` is set on Linux.
- `python3 scripts/gen-plan-index.py` regenerates `.claude/plans/INDEX.md`.

## Validation commands

```bash
python -m pytest tests/test_delegation_layer.py -q
ruff check src/ tests/ scripts/ .claude/operations/scripts/
python3 scripts/gen-plan-index.py --check
```

macOS `ps` does not cut at 80 columns, so the failing case shows only on Linux. The red proof is `main` itself
(run for 975bb0f3: four Linux test jobs and coverage fail on this test). The green proof is this PR's Linux
test and coverage jobs. `security-scan` stays red until #119 merges; that is not this change.

## Rollback

Revert the commit. The hook writes one small JSON file per session and nothing else depends on the flag.

## Risks

- **A `ps` that rejects `-ww`.** `_from_argv` then reads empty output and returns None, and the hook falls
  through to the environment and settings and still exits 0. Linux procps and macOS `ps` both accept it.

## Agreed rules checked

- G-001 / G-004: no push or merge to `main`; a PR is opened for the owner to merge.
- G-040: the test file is 637 lines today, over the 200-line rule, before this change; splitting it is not
  part of this fix.
