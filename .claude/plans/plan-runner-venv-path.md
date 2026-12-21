# Plan: runner test env puts the runner venv bin first on PATH

**Tier:** 1 (single module, one behaviour, additive test)

## Problem
`ck queue runner` runs as an sshd forced command with a bare PATH. `Worker._env`
(src/claudekit/queue/runner_work.py) copies PATH/HOME/LANG from the runner's own
environ, so tests that shell out to `ruff` (tests/test_fleet_skill_phase_a.py:582)
cannot find it, though it sits in the venv that `cfg.python` points at.

## Files:
- src/claudekit/queue/runner_work.py (edit `Worker._env`)
- tests/queue_flow/test_runner_work_path.py (new file, added by this change)
- .claude/plans/plan-runner-venv-path.md (this file)

## Steps
1. In `Worker._env`, after the `_ENV_KEYS` copy, compute `venv_bin = os.path.dirname(self.d.cfg.python)`.
   Split PATH on `os.pathsep` (missing/empty PATH gives an empty list), drop entries equal to
   `venv_bin`, and set `env["PATH"] = os.pathsep.join([venv_bin, *rest])`. This keeps it first
   with no duplicate and handles a missing PATH. Skip when `cfg.python` has no dirname (bare name such as the default `python3`): PATH is then unchanged. `cfg.python` is used as configured (absolute in the runner config); no abspath. `_keep_awake` also uses `_env()`, so `caffeinate` gets the same PATH; harmless.
2. No other module changes; secrets stay excluded (only the three keys + GIT_TERMINAL_PROMPT).

## Test
New file; tests pass `make_runner(tmp_path, python=<abs venv>/bin/python)` (the default is bare `python3`). Cases: (a) venv bin is first and the original PATH follows; (b) already-first is not
duplicated; (c) missing PATH yields just the venv bin and no secrets leak; (d) bare `python3` leaves PATH unchanged, no empty entry. Run through
`Worker(rig.work_deps()).run(job)` and read the env recorded by the fake spawner.
(a) and (c) fail on unpatched code; (b) and (d) are guards that pass on both.
Command: `pytest -q -p no:cacheprovider tests/queue_flow/test_runner_work_path.py tests/queue_flow`.

## Security
No new env keys leak; PATH gains one directory the runner config already trusts (its own python).
