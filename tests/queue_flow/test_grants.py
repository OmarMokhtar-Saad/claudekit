"""Grant validation, queue effects and the real inbox path with the grant log."""
from __future__ import annotations

import json

import pytest

from claudekit.queue import grants
from claudekit.queue.handlers import build_handlers
from claudekit.queue.inbox import Inbox
from claudekit.queue.schema_types import Queue
from tests.queue_flow.helpers.fakes import NOW, FixedClock, make_entry, seed_queue, seq_uuid

HASH = "ab" * 32


def grant(verb="approve", **kw) -> dict:
    base = {"verb": verb, "repo": "demo", "prompt_sha256": HASH, "session_id": "sess-1",
            "work_id": "w1"}
    if verb in grants.PR_VERBS:
        base["pr"] = 5
    base.update(kw)
    return {k: v for k, v in base.items() if v is not ...}


@pytest.mark.parametrize("payload", [
    "x",
    grant(prompt_sha256=...),
    grant(prompt_sha256="ab" * 31),
    grant(prompt_sha256="AB" * 32),
    grant(verb="merge"),
    grant(pr=...),
    grant("pause", pr=3),
    grant(pr=True),
    grant(pr=0),
    grant(session_id="bad id"),
    grant(session_id=...),
    grant(work_id="a b"),
    grant(repo="../x"),
])
def test_validate_rejects(payload):
    with pytest.raises(ValueError):
        grants.validate(payload)


def test_validate_drops_unknown_keys_and_allows_no_work_id():
    out = grants.validate(grant("pause", work_id=None, extra="x"))
    assert out == {"verb": "pause", "repo": "demo", "pr": None, "prompt_sha256": HASH,
                   "session_id": "sess-1", "work_id": None}


def queue_with(*entries) -> Queue:
    queue = Queue(repo="demo")
    queue.entries.extend(entries)
    return queue


def test_approve_adds_label_once_and_an_event_each_time():
    entry = make_entry(pr=5)
    queue = queue_with(entry)
    grants.apply(queue, grant(), NOW)
    grants.apply(queue, grant(), NOW)
    assert entry.labels == [grants.APPROVED_LABEL]
    assert len(entry.events) == 2 and entry.state == "queued"
    assert "grant abababab" in entry.events[0].note


def test_typed_approve_is_bound_to_the_current_commit():
    entry = make_entry(pr=5)
    grants.apply(queue_with(entry), grant(), NOW)
    assert entry.approved_sha == entry.head_sha
    assert "approved aaaaaaa " in entry.events[-1].note


def test_comment_approve_gives_no_approval_for_protected_files():
    entry = make_entry(pr=5)
    grants.apply(queue_with(entry), grant(session_id=grants.COMMENT_SESSION_PREFIX + "5"), NOW)
    assert entry.approved_sha is None and entry.labels == [grants.APPROVED_LABEL]
    assert "typed /queue approve" in entry.events[-1].note


def test_drop_clears_the_approval():
    entry = make_entry(pr=5)
    queue = queue_with(entry)
    grants.apply(queue, grant(), NOW)
    grants.apply(queue, grant("drop"), NOW)
    assert entry.approved_sha is None


def test_drop_removes_entry():
    entry = make_entry(pr=5, position=2, eta_s=60)
    grants.apply(queue_with(entry), grant("drop"), NOW)
    assert entry.state == "removed" and entry.position is None and entry.eta_s is None
    assert entry.events[-1].state == "removed"


@pytest.mark.parametrize("payload, entry", [
    (grant(), make_entry(pr=5, state="merged")),
    (grant("drop"), make_entry(pr=5, state="failed")),
    (grant(pr=9), make_entry(pr=5)),
    (grant(repo="other"), make_entry(pr=5)),
])
def test_apply_refuses(payload, entry):
    with pytest.raises(ValueError):
        grants.apply(queue_with(entry), payload, NOW)


def test_pause_and_resume_flip_idempotently():
    queue = queue_with()
    grants.apply(queue, grant("pause"), NOW)
    grants.apply(queue, grant("pause"), NOW)
    assert queue.paused is True
    grants.apply(queue, grant("resume"), NOW)
    assert queue.paused is False


def rig(tmp_path, log):
    clock = FixedClock()
    store = seed_queue(tmp_path / "state", "demo", [make_entry(pr=5)], clock)
    inbox = Inbox(tmp_path / "inbox", clock, seq_uuid())
    return store, inbox, build_handlers(log)


def test_ingest_accepts_and_logs_one_line(tmp_path):
    log = grants.GrantLog(tmp_path / "state" / "grants.log", FixedClock())
    store, inbox, handlers = rig(tmp_path, log)
    inbox.drop("grant", grant())
    assert inbox.ingest(store, handlers)["ingested"] == 1
    assert list((tmp_path / "inbox").glob("*.json")) == []
    lines = (tmp_path / "state" / "grants.log").read_text().splitlines()
    assert len(lines) == 1 and json.loads(lines[0])["prompt_sha256"] == HASH
    with store.transaction("demo") as queue:
        assert queue.entries[0].labels == [grants.APPROVED_LABEL]


def test_ingest_rejects_grant_without_hash(tmp_path):
    log = grants.GrantLog(tmp_path / "state" / "grants.log", FixedClock())
    store, inbox, handlers = rig(tmp_path, log)
    inbox.drop("grant", grant(prompt_sha256=...))
    assert inbox.ingest(store, handlers)["rejected"] == 1
    rejected = tmp_path / "inbox" / "rejected"
    assert len(list(rejected.glob("*.why"))) == 1
    assert not (tmp_path / "state" / "grants.log").exists()
    with store.transaction("demo") as queue:
        assert queue.entries[0].labels == [] and queue.entries[0].events == []


def test_failing_log_rejects_grant_and_leaves_queue_unchanged(tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("file, not a dir")
    log = grants.GrantLog(blocker / "grants.log", FixedClock())
    store, inbox, handlers = rig(tmp_path, log)
    inbox.drop("grant", grant())
    assert inbox.ingest(store, handlers)["rejected"] == 1
    with store.transaction("demo") as queue:
        assert queue.entries[0].labels == [] and queue.entries[0].events == []
