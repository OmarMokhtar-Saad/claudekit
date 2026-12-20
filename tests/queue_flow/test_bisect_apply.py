"""bisect_apply: terminal outcomes of a bisect over a 4-member red batch."""
from __future__ import annotations

from claudekit.queue.batch import NEEDS_OWNER
from claudekit.queue.bisect_apply import RED_CAP, apply_abort, apply_culprit, apply_flaky
from claudekit.queue.schema_types import Batch, Queue
from tests.queue_flow.helpers.fakes import NOW, make_entry

BID = "b-20261220-abc123"
STAMP = "2026-12-20T12:00:00Z"


def rig(attempts=(0, 0, 0, 0)):
    entries = [make_entry(pr=i + 1, state="ready", batch_id=BID, attempts=a,
                          failure_reason="red_batch", failed_tests=["t::x"])
               for i, a in enumerate(attempts)]
    parent = Batch(id=BID, base_sha="a" * 40, staging_sha="b" * 40, state="bisecting",
                   members=[{"pr": e.pr, "head_sha": e.head_sha} for e in entries],
                   nonce="c" * 32, started_at=STAMP, worktree="")
    return Queue(repo="demo", entries=entries, batches=[parent]), parent, entries


def test_culprit_marks_failed_and_frees_others():
    queue, parent, es = rig()
    apply_culprit(queue, parent, 2, ["tests/a.py::t"], NOW)
    assert (es[2].state, es[2].failure_reason) == ("failed", "bisect_culprit")
    assert es[2].failed_tests == ["tests/a.py::t"] and es[2].batch_id is None
    for e in (es[0], es[1], es[3]):
        assert (e.state, e.batch_id, e.failure_reason) == ("ready", None, None)
        assert e.failed_tests == [] and e.attempts == 0
    assert (parent.state, parent.finished_at) == ("red", STAMP)


def test_culprit_note_lists_prefix():
    queue, parent, es = rig()
    apply_culprit(queue, parent, 2, [], NOW)
    note = es[2].events[-1].note
    assert "PR 1" in note and "PR 2" in note and "PR 3" in note and "PR 4" not in note


def test_culprit_charges_only_culprit_and_caps():
    queue, parent, es = rig(attempts=(2, 0, 2, 2))
    apply_culprit(queue, parent, 1, [], NOW)
    assert es[1].attempts == 1 and NEEDS_OWNER not in es[1].labels
    assert [e.attempts for e in (es[0], es[2], es[3])] == [2, 2, 2]
    assert all(NEEDS_OWNER not in e.labels for e in (es[0], es[2], es[3]))


def test_culprit_at_cap_gets_needs_owner():
    queue, parent, es = rig(attempts=(RED_CAP - 1, 0, 0, 0))
    apply_culprit(queue, parent, 0, [], NOW)
    assert es[0].attempts == RED_CAP and NEEDS_OWNER in es[0].labels


def test_flaky_charges_nobody():
    queue, parent, es = rig(attempts=(2, 2, 0, 0))
    apply_flaky(queue, parent, NOW)
    assert all(e.state == "ready" and e.batch_id is None for e in es)
    assert all(e.failure_reason is None for e in es)
    assert [e.attempts for e in es] == [2, 2, 0, 0]
    assert all(NEEDS_OWNER not in e.labels for e in es)
    assert "flaky" in es[0].events[-1].note
    assert (parent.state, parent.finished_at) == ("red", STAMP)


def test_abort_cancels_and_charges_everyone():
    queue, parent, es = rig(attempts=(2, 0, 0, 1))
    apply_abort(queue, parent, NOW, "pro unreachable")
    assert (parent.state, parent.finished_at) == ("cancelled", STAMP)
    assert [e.attempts for e in es] == [3, 1, 1, 2]
    assert [NEEDS_OWNER in e.labels for e in es] == [True, False, False, False]
    assert all(e.state == "ready" and e.batch_id is None for e in es)
    assert "pro unreachable" in es[1].events[-1].note
