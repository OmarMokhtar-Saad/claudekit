"""Event notes say what really happened: checks-only reds and green batches."""
from __future__ import annotations

import pytest

from claudekit.queue import batch as bt
from claudekit.queue.checks import iso_utc
from claudekit.queue.schema_types import Batch, Queue
from tests.queue_flow.helpers.fakes import NOW, SHA, make_entry

BID = "b-20261224-000001"


def rig():
    """1-member batch in testing."""
    entry = make_entry(pr=1, state="testing", batch_id=BID)
    batch = Batch(id=BID, base_sha="c" * 40, staging_sha="d" * 40, state="testing",
                  members=[{"pr": 1, "head_sha": SHA}], nonce="0" * 32,
                  started_at=iso_utc(NOW), worktree="")
    return Queue(repo="demo", entries=[entry], batches=[batch]), batch, entry


@pytest.mark.parametrize("failed,note", [
    (["checks:lint", "checks:docs-drift"], "checks red, suite skipped"),
    (["checks:lint", "tests/t.py::test_x"], "suite red"),
    ([], "suite red"),
], ids=["checks-only", "mixed", "empty"])
def test_red_note(failed, note):
    queue, batch, entry = rig()
    bt.apply_red(queue, batch, failed, NOW)
    assert (entry.state, entry.failure_reason) == ("failed", "suite_red")
    assert entry.events[-1].note == note


def test_green_note_does_not_say_dry():
    queue, batch, entry = rig()
    bt.apply_green(queue, batch, NOW, "; extra")
    assert entry.events[-1].note == "would land; extra"
