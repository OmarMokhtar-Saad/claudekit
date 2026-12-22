"""The real repo satisfies every guard of the CI `checks` job.

The bad-tree cases that prove each guard can fail live in tests/ci_checks/test_guards.py.
"""

from pathlib import Path

import pytest
from ci_checks.helpers.loader import load_script

REPO = Path(__file__).resolve().parent.parent
GUARDS = (
    "guard_settings_hooks",
    "guard_no_skip_permissions",
    "guard_ops_scripts",
    "guard_action_pins",
    "guard_mcp_floating",
)


@pytest.mark.parametrize("name", GUARDS)
def test_the_repo_is_clean(monkeypatch, name):
    guards = load_script(monkeypatch, "ci_checks_guards")
    assert getattr(guards, name)(REPO) == []
