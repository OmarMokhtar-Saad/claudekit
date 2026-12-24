"""Shared pytest fixtures.

`reflection_env` is the isolation primitive the reflection tests need. Two properties,
both load-bearing:

  * REDIRECTION - `CLAUDEKIT_REFLECTION_DIR` / `CLAUDEKIT_REFLECTION_INBOX` point at a
    per-test directory, so no test can read or write the developer's real ledger under
    the OS temp dir (`reflection.ledger_dir()` falls back there when the variable is
    unset, and that fallback is shared by every session on the host).
  * RESTORATION - the caller's previous values are put back on teardown. Popping them
    instead, as these fixtures used to, mutates process-global state: any test that ran
    later in the same process with an ambient `CLAUDEKIT_REFLECTION_DIR` exported would
    silently retarget the real temp dir, and its result would then depend on whether a
    reflection test happened to run first. That is an order dependence, not a test.

`ECC_HOOK_PROFILE` is forced here too (project convention: a hook result must never
depend on the developer's own session profile).

`_no_live_session` (autouse) drops the variables that tie a process to the live,
cc-supervised Claude session that started pytest (main thread or subagent). On 2026-12-20 a
subagent's test run inherited `CK_HANDOFF_SLOT`, deleted that session's parked restart, and
left it idle for good. Tests that need one of these set it themselves (monkeypatch or a
subprocess env); that runs after this fixture, so they are unaffected.
"""

import os
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest


def pytest_configure(config):
    pin_tests_package()  # see _tests_pin.py: a foreign `tests` must not shadow ours
    config.addinivalue_line(
        "markers", "serial: timing-bound; CI runs it outside the parallel pass"
    )
    # The editable install points at the main checkout; a worktree must test its own src/.
    src = str(Path(__file__).resolve().parents[1] / "src")
    if src not in sys.path:
        sys.path.insert(0, src)
    inherited = os.environ.get("PYTHONPATH")
    os.environ["PYTHONPATH"] = src + (os.pathsep + inherited if inherited else "")
    for name in [m for m in sys.modules if m == "claudekit" or m.startswith("claudekit.")]:
        del sys.modules[name]


@contextmanager
def scoped_env(**overrides):
    """Set environment variables for the duration of the block, then restore exactly
    what was there before - including absence."""
    previous = {name: os.environ.get(name) for name in overrides}
    try:
        for name, value in overrides.items():
            os.environ[name] = value
        yield dict(overrides)
    finally:
        for name, value in previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


LIVE_SESSION_ENV = (
    "CK_HANDOFF_SLOT",
    "CK_CHAIN_ID",
    "CK_SESSION_GEN",
    "CK_HANDOFF_RESUME",
    "CK_WORK_ID",
    "CLAUDE_CODE_SESSION_ID",
    "CLAUDE_SESSION_ID",
)


@pytest.fixture(autouse=True)
def _no_live_session():
    """No test sees the live session's restart slot, chain or work id.

    Saves and restores by hand, never via `monkeypatch`: an autouse fixture that takes
    `monkeypatch` sets it up before every other fixture, so its undo runs LAST and puts
    back values a test's own monkeypatch.setenv layered over a `scoped_env` that already
    restored (CLAUDE_PROJECT_DIR leaked to later tests on the worker that way)."""
    saved = {name: os.environ.pop(name) for name in LIVE_SESSION_ENV if name in os.environ}
    yield
    os.environ.update(saved)


@pytest.fixture()
def reflection_env(tmp_path):
    """Per-test ledger and inbox directories, restored on teardown."""
    # A receipt is bridged into `<project>/.claude/knowledge/issues/` when that directory
    # exists. Left unset, the project root resolves to the real repo and an accepted
    # example receipt rewrites the tracked reflection-c8d887f42d4b.md. Pin it to an empty
    # per-test dir so the bridge is a no-op.
    project = tmp_path / "reflection-project"
    project.mkdir(exist_ok=True)
    overrides = {
        "CLAUDE_PROJECT_DIR": str(project),
        "CLAUDEKIT_REFLECTION_DIR": str(tmp_path / "ledger"),
        "CLAUDEKIT_REFLECTION_INBOX": str(tmp_path / "inbox"),
        "ECC_HOOK_PROFILE": "minimal",
    }
    with scoped_env(**overrides) as active:
        yield active

# the lifecycle fixture shared by tests/test_worktree_*.py
from _tests_pin import pin_tests_package  # noqa: E402
from _worktree_fixtures import wt_env  # noqa: E402,F401


# --- merge-queue drill (plan-queue-fake-pr-drill Step 4): never merge ---
import tempfile  # noqa: E402

HARD = "tests/test_queue_agent_ship_docs.py::test_ship_command_routes_queued_repos_through_ck_ship"
FLAKY = "tests/test_queue_agent_ship_docs.py::test_claude_md_states_the_merge_rule"
_MARK = Path(tempfile.gettempdir()) / "ck-drill-flaky-202612240634"


def pytest_runtest_call(item):
    if item.nodeid == HARD:
        raise AssertionError("drill: never land")
    if item.nodeid == FLAKY and not _MARK.exists():
        _MARK.touch()
        raise AssertionError("drill: flaky once")
