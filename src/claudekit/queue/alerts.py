"""Over-20-minute alerts and the green-ready-for-merge notice. Events only; never batch state."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from claudekit.queue.batch import NEEDS_OWNER, parse_iso
from claudekit.queue.checks import append_event
from claudekit.queue.schema_types import TERMINAL, Batch, Entry, Queue

PREFIX = "over 20 min: "
READY_NOTE = "green, ready for your merge"


def _batch_of(queue: Queue, entry: Entry):
    return next((b for b in queue.batches if b.id == entry.batch_id), None) if entry.batch_id else None


def _pro_stale(queue: Queue, batch: Optional[Batch], now: datetime, heartbeat_s: int) -> bool:
    """Stale when the newest sign of the Pro (a heartbeat or this batch's start) is older than
    ``heartbeat_s``, the reconcile heartbeat rule. Never stale before the first heartbeat."""
    reachable = parse_iso(queue.stats.pro_reachable_at)
    if reachable is None:
        return False
    started = parse_iso(batch.started_at) if batch is not None else None
    seen = max(t for t in (reachable, started) if t)
    return (now - seen).total_seconds() > heartbeat_s


def outage_state(queue: Queue) -> Optional[str]:
    """``None``, ``"suspect"`` or ``"outage"``. Unreadable stored content counts as an outage."""
    if queue.outage is None:
        return None
    return "suspect" if queue.outage.get("state") == "suspect" else "outage"


def reason_for(queue: Queue, entry: Entry, now: datetime, heartbeat_s: int) -> str:
    if queue.paused:
        return "paused"
    if outage_state(queue) == "outage":
        return "runner_outage"
    batch = _batch_of(queue, entry)
    if entry.failure_reason or (batch is not None and batch.state in ("red", "bisecting")):
        return "red"
    if _pro_stale(queue, batch, now, heartbeat_s):
        return "pro_unreachable"
    return "waiting_for_suite"


def _last_note(entry: Entry) -> str:
    return entry.events[-1].note if entry.events else ""


def _last_alert(entry: Entry) -> str:
    """The newest over-20-min note, so other events in between do not re-trigger it."""
    for event in reversed(entry.events):
        if (event.note or "").startswith(PREFIX):
            return event.note
    return ""


def apply(queue: Queue, now: datetime, heartbeat_s: int) -> int:
    """One event per open over-20-min entry whose reason changed; returns the events added."""
    added = 0
    for entry in queue.entries:
        if entry.state in TERMINAL or not entry.over_20min:
            continue
        note = PREFIX + reason_for(queue, entry, now, heartbeat_s)
        if _last_alert(entry) != note:
            append_event(queue, entry, entry.state, note, now)
            added += 1
    return added


def ready_for_merge(queue: Queue, now: datetime, *, landable: bool) -> int:
    """When the lander will not merge (repo not allowed or ``land`` off): tell the owner, once.

    ``landable`` is computed by the caller: ``land_rules.allowed(repo, slug)`` and ``land`` is 1.
    """
    if landable:
        return 0
    added = 0
    for batch in queue.batches:
        if batch.state != "would_land":
            continue
        for entry in queue.entries:
            if entry.batch_id != batch.id or entry.state in TERMINAL:
                continue
            if NEEDS_OWNER in entry.labels or _last_note(entry) == READY_NOTE:
                continue
            append_event(queue, entry, entry.state, READY_NOTE, now)
            entry.labels.append(NEEDS_OWNER)
            added += 1
    return added
