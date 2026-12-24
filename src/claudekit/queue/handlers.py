"""Inbox handlers: ``(queue, payload, now)`` mutate the transaction's queue or raise ValueError."""
from __future__ import annotations

from datetime import datetime
from types import MappingProxyType
from typing import Any, Callable, Mapping, Optional

from claudekit.queue import checks, dispatch_holds, grants
from claudekit.queue.schema_types import MACHINES, TERMINAL, Entry, Queue


def _text(payload: dict, key: str, required: bool = True) -> Optional[str]:
    value = payload.get(key)
    if value is None and not required:
        return None
    if not isinstance(value, str) or (required and not value):
        raise ValueError(f"{key}: need a non-empty string")
    return value


def _validate(queue: Queue, payload: dict) -> dict:
    if payload.get("repo") != queue.repo:
        raise ValueError("repo: does not match the queue")
    pr = payload.get("pr")
    if isinstance(pr, bool) or not isinstance(pr, int) or pr <= 0:
        raise ValueError("pr: need an int > 0")
    if not checks.is_sha40(payload.get("head_sha")):
        raise ValueError("head_sha: need 40 lowercase hex")
    if payload.get("machine") not in MACHINES:
        raise ValueError("machine: need pro or air")
    return {
        "pr": pr,
        "head_sha": payload["head_sha"],
        "machine": payload["machine"],
        "work_id": _text(payload, "work_id"),
        "title": checks.clean_text(_text(payload, "title") or "", 200),
        "author": checks.clean_text(_text(payload, "author", False) or "", 200),
        "base": _text(payload, "base", False) or queue.trunk,
    }


def _requeue(queue: Queue, entry: Entry, fields: dict, now: datetime) -> None:
    dispatch_holds.release(entry)
    entry.attempts += 1
    entry.head_sha = fields["head_sha"]
    entry.title = fields["title"]
    entry.enqueued_at = checks.iso_utc(now)
    entry.merged_at = entry.batch_id = entry.failure_reason = None
    entry.position = entry.eta_s = None
    entry.failed_tests = []
    checks.append_event(queue, entry, "queued", f"re-queued (attempt {entry.attempts})", now)


def enqueue(queue: Queue, payload: dict, now: datetime) -> None:
    fields = _validate(queue, payload)
    entry = next((e for e in queue.entries if e.pr == fields["pr"]), None)
    if entry is None:
        entry = Entry(enqueued_at=checks.iso_utc(now), **fields)
        queue.entries.append(entry)
        checks.append_event(queue, entry, "queued", "enqueued", now)
    elif entry.state in TERMINAL:
        _requeue(queue, entry, fields, now)
    else:
        entry.title = fields["title"]
        if entry.head_sha != fields["head_sha"]:
            note = f"head changed {entry.head_sha[:7]}\u2192{fields['head_sha'][:7]}"
            entry.head_sha, entry.recheck = fields["head_sha"], True
            checks.append_event(queue, entry, entry.state, note, now)


Handler = Callable[[Queue, dict, datetime], Any]
HANDLERS: Mapping[str, Handler] = MappingProxyType({"enqueue": enqueue})


def build_handlers(grant_log: Optional[Callable[[dict], None]] = None,
                   dry_run: Optional[Handler] = None) -> Mapping[str, Handler]:
    """HANDLERS plus the grant handler (logged through grant_log) and, if given, dry-run."""
    handlers = {**HANDLERS, "grant": grants.make_handler(grant_log)}
    if dry_run is not None:
        handlers["dry-run"] = dry_run
    return MappingProxyType(handlers)
