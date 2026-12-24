"""The ``needs-owner`` label for not-eligible holds: set on hold, removed on promote or requeue."""
from __future__ import annotations

from datetime import datetime

from claudekit.queue import eligibility as el
from claudekit.queue.batch import NEEDS_OWNER
from claudekit.queue.bisect_apply import RED_CAP
from claudekit.queue.checks import append_event
from claudekit.queue.schema_types import Entry, Queue

# The failure codes whose ``needs-owner`` this module owns.
OWNER_CODES = el.HEAVY_REASONS + ("conflict",)


def hold(entry: Entry, queue: Queue, reason: str, now: datetime) -> None:
    """Hold for the owner: one event per reason code, label kept on every tick."""
    code = el.reason_code(reason)
    if NEEDS_OWNER not in entry.labels:
        entry.labels.append(NEEDS_OWNER)
    if entry.failure_reason != code:
        entry.failure_reason = code
        append_event(queue, entry, "queued", f"not eligible: {reason}", now)


def release(entry: Entry) -> None:
    """Remove the label this module owns. Call before ``failure_reason`` is cleared.

    A label at the bisect red cap stays, even when a later code overwrote the cap's code.
    """
    code = el.reason_code(entry.failure_reason or "")
    if code in OWNER_CODES and entry.attempts < RED_CAP:
        entry.labels = [lb for lb in entry.labels if lb != NEEDS_OWNER]
