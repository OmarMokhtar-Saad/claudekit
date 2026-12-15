"""Workflow concurrency: one slot per pushed commit, and only pull requests cancel."""
from pathlib import Path

import pytest

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"
TAIL = "${{ github.event.pull_request.number || (github.event_name == 'push' && github.sha) || github.ref }}"


def _concurrency_value(name, key):
    prefix = key + ":"
    for line in (WORKFLOWS / name).read_text(encoding="utf-8").splitlines():
        if line.strip().startswith(prefix):
            return line.strip()[len(prefix):].strip()
    raise AssertionError("%s has no concurrency %s" % (name, key))


@pytest.mark.parametrize("name", ["ci.yml", "security.yml"])
def test_push_runs_get_one_slot_per_commit(name):
    """Old behaviour: pushes to main shared one group, so a pending run was replaced by the
    next push and that commit's run was skipped."""
    group = _concurrency_value(name, "group")
    assert group.endswith("${{ github.event_name }}-" + TAIL), group


@pytest.mark.parametrize("name", ["ci.yml", "security.yml"])
def test_only_pull_requests_cancel_in_progress(name):
    assert _concurrency_value(name, "cancel-in-progress") == "${{ github.event_name == 'pull_request' }}"
