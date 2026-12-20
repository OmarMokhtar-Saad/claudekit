# Plan: no claudekit test sees the live session's env

Goal: a pytest run started inside a cc-supervised Claude session (main thread or subagent) cannot
read or act on that session's restart slot, chain, or work id.

Why: on 2026-12-20 a subagent ran agent-config tests that inherited `CK_HANDOFF_SLOT` and deleted the
live session's `<slot>.wait`, stranding its restart (fixed in agent-config PR fix/handoff-wait-leak).
claudekit tests run in the same sessions, and the queue work (S9 handoff writer, S11 dispatch) brings
handoff and work-id code into claudekit: `CK_WORK_ID` is already read by
src/claudekit/cli/queue/command.py:77 and src/claudekit/queue/workid.py:52, so today an ambient
`CK_WORK_ID` from the developer's session changes queue test results.

Approach: one autouse fixture in tests/conftest.py, next to the existing isolation helpers.

Tier: 1

Files:
- tests/conftest.py
- tests/test_conftest_live_env.py (new)

## Step 1: tests/conftest.py
Add module constant `LIVE_SESSION_ENV = ("CK_HANDOFF_SLOT", "CK_CHAIN_ID", "CK_SESSION_GEN",
"CK_HANDOFF_RESUME", "CK_WORK_ID", "CLAUDE_CODE_SESSION_ID", "CLAUDE_SESSION_ID")` and an autouse
fixture `_no_live_session()` that pops each present name and restores it after `yield`. Not
`monkeypatch`: an autouse fixture taking it sets monkeypatch up first, so its undo runs last and
re-leaks values a test patched over a `scoped_env` (CI: CLAUDE_PROJECT_DIR from test_reflection_gate). Extend the module
docstring with one paragraph (why, the incident). Tests that need one of these set it themselves with
monkeypatch.setenv or a subprocess env, which runs after the autouse fixture, so they are unaffected.

## Step 2: tests/test_conftest_live_env.py (new)
- every name in LIVE_SESSION_ENV is unset inside a test, when the pytest process was started with all
  of them set: spawn `sys.executable -m pytest -q -p no:cacheprovider -p conftest <inline test file
  under tmp_path>` with `PYTHONPATH=tests` (so `-p conftest` loads the real tests/conftest.py as a
  plugin) and an env holding every name; the inline test asserts each is absent and that a decoy
  `<slot>.wait` file still exists. A subprocess is required: in-process `monkeypatch` cannot
  reproduce env present before the fixture runs.
- a test that sets CK_WORK_ID via monkeypatch.setenv sees its own value (fixture order).
- a monkeypatch.setenv layered over a `scoped_env` fixture leaks nothing to the next test.
- the inner run gets its own `--basetemp`, or it prunes the outer xdist workers' tmp_path dirs.

## Verify
Targeted: `python3 -m pytest tests/test_conftest_live_env.py tests/ -k "queue or workid" -q` from the
worktree, with CK_WORK_ID=ambient and CK_HANDOFF_SLOT=/nonexistent exported: green. Lint: repo's ruff.

## Landing
Branch fix/test-live-env-scrub, PR to main (CI ci-ok + security-scan). Owner merges.
