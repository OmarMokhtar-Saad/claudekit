"""Shared fakes and spawn-safe worker functions for the queue tests."""
from __future__ import annotations

import itertools
import uuid
from datetime import datetime, timezone
from pathlib import Path

from claudekit.queue.handlers import HANDLERS
from claudekit.queue.inbox import Inbox
from claudekit.queue.schema_types import Entry
from claudekit.queue.store import LockTimeout, Store

SHA = "a" * 40
SHA2 = "b" * 40
NOW = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)


class FixedClock:
    def __init__(self, moment: datetime = NOW) -> None:
        self.moment = moment

    def __call__(self) -> datetime:
        return self.moment


def seq_uuid():
    counter = itertools.count(1)
    return lambda: f"{next(counter):08d}"


def real_uuid():
    return lambda: uuid.uuid4().hex


def make_entry(**kw) -> Entry:
    fields = dict(pr=1, title="t", author="a", head_sha=SHA, base="main", work_id="w1",
                  machine="pro", enqueued_at="2026-12-20T12:00:00Z")
    fields.update(kw)
    return Entry(**fields)


def tmp_store(tmp_path: Path, clock=None) -> Store:
    return Store(tmp_path / "state", clock or FixedClock())


def enqueue_payload(pr: int, sha: str = SHA, **kw) -> dict:
    payload = {"repo": "demo", "pr": pr, "head_sha": sha, "work_id": "w", "machine": "pro",
               "title": f"PR {pr}"}
    payload.update(kw)
    return payload


def drop_many(inbox_dir: str, start: int, count: int) -> None:
    inbox = Inbox(Path(inbox_dir), lambda: datetime.now(timezone.utc), real_uuid())
    for i in range(count):
        inbox.drop("enqueue", enqueue_payload(start + i))


def ingest_once(inbox_dir: str, state_dir: str, result_q) -> None:
    clock = lambda: datetime.now(timezone.utc)  # noqa: E731
    inbox = Inbox(Path(inbox_dir), clock, real_uuid())
    result_q.put(inbox.ingest(Store(Path(state_dir), clock), HANDLERS))


def hold_lock(root: str, held_evt, release_evt) -> None:
    store = Store(Path(root), lambda: datetime.now(timezone.utc))
    with store.transaction("demo"):
        held_evt.set()
        release_evt.wait(30)


def try_lock(root: str, result_q) -> None:
    store = Store(Path(root), lambda: datetime.now(timezone.utc))
    try:
        with store.transaction("demo", timeout=0.2):
            result_q.put("locked")
    except LockTimeout:
        result_q.put("timeout")
