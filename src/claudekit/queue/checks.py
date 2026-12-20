"""The one helper for repeated checks: ids, text hygiene and the only event writer."""
from __future__ import annotations

import re
from datetime import datetime, timezone

from claudekit.queue.schema_types import Entry, Event, Queue

MAX_EVENTS = 200
_SHA40 = re.compile(r"^[0-9a-f]{40}$")
_REPO = re.compile(r"^[A-Za-z0-9._-]{1,100}$")


def is_sha40(s: object) -> bool:
    return isinstance(s, str) and _SHA40.match(s) is not None


def valid_repo(s: object) -> bool:
    return isinstance(s, str) and s not in (".", "..") and _REPO.match(s) is not None


def clean_text(s: str, cap: int) -> str:
    """Strip C0/C1 control characters (newlines and tabs included) and cap the length."""
    kept = "".join(ch for ch in s if not (ord(ch) <= 0x1F or 0x7F <= ord(ch) <= 0x9F))
    return kept[:cap]


def iso_utc(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def append_event(queue: Queue, entry: Entry, state: str, note: str, now: datetime) -> Event:
    """The only writer of entry.events: repo-wide id, cleaned note, sets entry.state."""
    event = Event(id=queue.next_event_id, at=iso_utc(now), state=state, note=clean_text(note, 500))
    queue.next_event_id += 1
    entry.state = state
    entry.events.append(event)
    del entry.events[:-MAX_EVENTS]
    return event
