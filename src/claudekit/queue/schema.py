"""Validated (de)serialisation of the queue file. Untrusted input never reaches a dataclass raw."""
from __future__ import annotations

import dataclasses
from typing import Any, Dict, Tuple

from claudekit.queue import checks
from claudekit.queue.schema_types import (
    BATCH_REQUIRED,
    BATCH_STATES,
    ENTRY_REQUIRED,
    EVENT_REQUIRED,
    MACHINES,
    QUEUE_REQUIRED,
    STATES,
    STATS_REQUIRED,
    VERSION,
    Batch,
    Entry,
    Event,
    Queue,
    Stats,
)

_NONE = type(None)
_S, _I, _B, _F = (str,), (int,), (bool,), (int, float)
_OS, _OI = (str, _NONE), (int, _NONE)
_LS, _LD = (list,), (list,)

# (field, allowed types) per record; module constants are tuples, never mutated.
_ENTRY: Tuple[Tuple[str, tuple], ...] = (
    ("pr", _I), ("title", _S), ("author", _S), ("head_sha", _S), ("base", _S), ("work_id", _S),
    ("machine", _S), ("state", _S), ("labels", _LS), ("ready_at", _OS), ("enqueued_at", _S),
    ("merged_at", _OS), ("batch_id", _OS), ("position", _OI), ("eta_s", _OI), ("attempts", _I),
    ("failure_reason", _OS), ("failed_tests", _LS), ("over_20min", _B), ("events", _LD),
    ("approved_sha", _OS), ("recheck", _B),
)
_EVENT: Tuple[Tuple[str, tuple], ...] = (("id", _I), ("at", _S), ("state", _S), ("note", _S))
_BATCH: Tuple[Tuple[str, tuple], ...] = (
    ("id", _S), ("base_sha", _S), ("staging_sha", _S), ("members", _LD), ("state", _S),
    ("nonce", _S), ("started_at", _S), ("finished_at", _OS), ("worktree", _S),
    ("created_by", _S), ("waived", (list,)), ("flaky", (list,)),
)
_STATS: Tuple[Tuple[str, tuple], ...] = (
    ("median_suite_s", _OI), ("setup_s", _I), ("red_rate_last20", _F), ("batches_total", _I),
    ("over_20min_total", _I), ("last_tick_at", _OS), ("pro_reachable_at", _OS),
    ("mirror_at", _OS),
)
_QUEUE: Tuple[Tuple[str, tuple], ...] = (
    ("repo", _S), ("trunk", _S), ("paused", _B), ("next_event_id", _I), ("entries", _LD),
    ("batches", _LD), ("stats", (dict,)), ("outage", (dict, type(None))),
    ("actions_down_at", _OS),
)
_CAPS = {"title": 200, "note": 500, "author": 200, "failure_reason": 200}


class SchemaError(ValueError):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def to_dict(obj: Any) -> Dict[str, Any]:
    return dataclasses.asdict(obj)


def _typed(label: str, name: str, value: Any, types: tuple) -> Any:
    if isinstance(value, bool) and bool not in types:
        raise SchemaError(f"{label}.{name}: wrong type bool")
    if not isinstance(value, types):
        raise SchemaError(f"{label}.{name}: wrong type {type(value).__name__}")
    if isinstance(value, str) and name in _CAPS:
        return checks.clean_text(value, _CAPS[name])
    return value


def _fields(raw: Any, label: str, spec: tuple, required: tuple) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        raise SchemaError(f"{label}: not an object")
    for key in required:
        if key not in raw:
            raise SchemaError(f"{label}: missing required key {key}")
    out = {}
    for name, types in spec:
        if name in raw:
            out[name] = _typed(label, name, raw[name], types)
    return out


def _check_sha(label: str, name: str, value: str) -> None:
    if not checks.is_sha40(value):
        raise SchemaError(f"{label}.{name}: not 40 lowercase hex")


def _check_in(label: str, name: str, value: str, allowed: tuple) -> None:
    if value not in allowed:
        raise SchemaError(f"{label}.{name}: unknown value {value!r}")


def event_from_dict(raw: Any) -> Event:
    f = _fields(raw, "event", _EVENT, EVENT_REQUIRED)
    _check_in("event", "state", f["state"], STATES)
    return Event(**f)


def entry_from_dict(raw: Any) -> Entry:
    f = _fields(raw, "entry", _ENTRY, ENTRY_REQUIRED)
    _check_sha("entry", "head_sha", f["head_sha"])
    if f.get("approved_sha") is not None:
        _check_sha("entry", "approved_sha", f["approved_sha"])
    _check_in("entry", "state", f["state"], STATES)
    _check_in("entry", "machine", f["machine"], MACHINES)
    for name in ("labels", "failed_tests"):
        if not all(isinstance(x, str) for x in f[name]):
            raise SchemaError(f"entry.{name}: items must be strings")
    f["events"] = [event_from_dict(e) for e in f["events"]]
    return Entry(**f)


def batch_from_dict(raw: Any) -> Batch:
    f = _fields(raw, "batch", _BATCH, BATCH_REQUIRED)
    _check_sha("batch", "base_sha", f["base_sha"])
    _check_sha("batch", "staging_sha", f["staging_sha"])
    _check_in("batch", "state", f["state"], BATCH_STATES)
    for member in f["members"]:
        if not (isinstance(member, dict) and isinstance(member.get("pr"), int)
                and checks.is_sha40(member.get("head_sha"))):
            raise SchemaError("batch.members: each item needs int pr and sha40 head_sha")
    return Batch(**f)


def stats_from_dict(raw: Any) -> Stats:
    return Stats(**_fields(raw, "stats", _STATS, STATS_REQUIRED))


def queue_from_dict(raw: Any) -> Queue:
    if not isinstance(raw, dict):
        raise SchemaError("queue: not an object")
    if raw.get("version") != VERSION or isinstance(raw.get("version"), bool):
        raise SchemaError(f"queue.version: {raw.get('version')!r} is not supported (need {VERSION})")
    if not isinstance(raw.get("outage"), (dict, _NONE)):
        # Garbled = an outage with no suspects, never a load failure. Truthy on purpose.
        raw = dict(raw, outage={"state": "outage", "suspects": []})
    f = _fields(raw, "queue", _QUEUE, QUEUE_REQUIRED)
    if not checks.valid_repo(f["repo"]):
        raise SchemaError("queue.repo: not a valid repo name")
    f["entries"] = [entry_from_dict(e) for e in f["entries"]]
    f["batches"] = [batch_from_dict(b) for b in f["batches"]]
    f["stats"] = stats_from_dict(f["stats"])
    return Queue(**f)
