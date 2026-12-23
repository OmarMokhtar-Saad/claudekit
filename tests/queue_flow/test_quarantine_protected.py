"""The quarantine policy code never auto-lands: a PR touching it needs the owner's tap."""
from __future__ import annotations

import pytest

from claudekit.queue.eligibility import is_protected

QUEUE = "src/claudekit/queue/"


@pytest.mark.parametrize("name", [
    "quarantine.py",
    "quarantine_pro.py",
    "quarantine_journal.py",
    "runner_report.py",
    "runner_retry.py",
    "eligibility.py",
])
def test_policy_module_is_protected(name):
    assert is_protected(QUEUE + name)
    assert is_protected("./" + (QUEUE + name).upper())


def test_other_queue_module_is_not():
    assert not is_protected(QUEUE + "batch.py")
