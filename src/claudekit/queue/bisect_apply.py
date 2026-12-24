"""Terminal bisect outcomes applied to the queue. Pure over Queue; events only via append_event."""
from __future__ import annotations

from datetime import datetime
from typing import Sequence

from claudekit.queue.batch import NEEDS_OWNER, is_live, live_members, members_of
from claudekit.queue.checks import append_event, iso_utc
from claudekit.queue.schema_types import Batch, Entry, Queue

RED_CAP = 3


def _finish(batch: Batch, state: str, now: datetime) -> None:
    batch.state, batch.finished_at = state, iso_utc(now)


def charge(entry: Entry) -> None:
    entry.attempts += 1
    if entry.attempts >= RED_CAP and NEEDS_OWNER not in entry.labels:
        entry.labels.append(NEEDS_OWNER)


_charge = charge


def _free(entry: Entry) -> None:
    entry.batch_id = None
    entry.position = entry.eta_s = None


def _release(queue: Queue, entry: Entry, note: str, now: datetime) -> None:
    _free(entry)
    entry.failure_reason = None
    entry.failed_tests = []
    append_event(queue, entry, "ready", note, now)


def apply_flaky(queue: Queue, parent: Batch, now: datetime) -> None:
    _finish(parent, "red", now)
    for entry in live_members(queue, parent):
        _release(queue, entry, "flaky: quarantined", now)


def apply_culprit(queue: Queue, parent: Batch, index: int, failed_tests: Sequence[str],
                  now: datetime) -> None:
    members = members_of(queue, parent)
    _finish(parent, "red", now)
    prefix = ", ".join(f"PR {e.pr}" for e in members[:index + 1])
    for i, entry in enumerate(members):
        if not is_live(entry, parent):
            continue
        if i != index:
            _release(queue, entry, "not the culprit; requeued", now)
            continue
        _free(entry)
        entry.failure_reason, entry.failed_tests = "bisect_culprit", list(failed_tests)
        charge(entry)
        append_event(queue, entry, "failed", f"bisect culprit (prefix {prefix})", now)


def apply_abort(queue: Queue, parent: Batch, now: datetime, why: str,
                charge: bool = True) -> None:
    _finish(parent, "cancelled", now)
    for entry in live_members(queue, parent):
        if charge:
            _charge(entry)  # the `charge` flag shadows the function here
        suffix = "" if charge else " (no attempt charged)"
        _release(queue, entry, f"bisect aborted: {why}{suffix}", now)
