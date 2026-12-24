import pytest

from claudekit.queue import grants
from claudekit.queue.batch import NEEDS_OWNER
from claudekit.queue.bisect_apply import RED_CAP
from claudekit.queue.handlers import enqueue
from claudekit.queue.schema_types import Queue
from queue_flow.helpers.fakes import NOW, SHA, SHA2, enqueue_payload, make_entry


def _queue() -> Queue:
    return Queue(repo="demo")


def test_new_enqueue_adds_queued_entry_and_one_event():
    queue = _queue()
    enqueue(queue, enqueue_payload(5), NOW)
    entry = queue.entries[0]
    assert (entry.state, entry.base, entry.attempts) == ("queued", "main", 0)
    assert [e.note for e in entry.events] == ["enqueued"]
    assert queue.next_event_id == 2


def test_same_sha_is_noop():
    queue = _queue()
    enqueue(queue, enqueue_payload(5), NOW)
    enqueue(queue, enqueue_payload(5), NOW)
    assert len(queue.entries) == 1 and len(queue.entries[0].events) == 1


def test_new_sha_updates_head_and_logs_event():
    queue = _queue()
    enqueue(queue, enqueue_payload(5), NOW)
    enqueue(queue, enqueue_payload(5, sha=SHA2), NOW)
    entry = queue.entries[0]
    assert entry.head_sha == SHA2 and entry.state == "queued"
    assert entry.events[-1].note == "head changed aaaaaaa\u2192bbbbbbb"


@pytest.mark.parametrize("state, batch_id", [
    ("ready", None), ("testing", "b-1"), ("bisecting", "b-1"), ("ready", "b-would-land"),
])
def test_new_sha_on_a_live_entry_needs_a_new_check(state, batch_id):
    queue = _queue()
    queue.entries.append(make_entry(pr=5, state=state, batch_id=batch_id))
    enqueue(queue, enqueue_payload(5), NOW)
    assert queue.entries[0].recheck is False
    enqueue(queue, enqueue_payload(5, sha=SHA2), NOW)
    assert queue.entries[0].recheck is True and queue.entries[0].state == state


def test_dropped_pr_enqueued_again_has_no_approval():
    queue = _queue()
    enqueue(queue, enqueue_payload(5), NOW)
    base = {"repo": "demo", "pr": 5, "prompt_sha256": "ab" * 32, "session_id": "s-1"}
    for verb in ("approve", "drop"):
        grants.apply(queue, {**base, "verb": verb}, NOW)
    enqueue(queue, enqueue_payload(5), NOW)
    assert queue.entries[0].state == "queued" and queue.entries[0].approved_sha is None


def test_terminal_entry_requeued_as_new_attempt():
    queue = _queue()
    enqueue(queue, enqueue_payload(5), NOW)
    queue.entries[0].state = "failed"
    queue.entries[0].failure_reason = "red"
    enqueue(queue, enqueue_payload(5, sha=SHA2), NOW)
    entry = queue.entries[0]
    assert (entry.attempts, entry.state, entry.failure_reason) == (1, "queued", None)
    assert entry.head_sha == SHA2 and len(entry.events) == 2


def test_terminal_requeue_takes_the_new_title():
    queue = _queue()
    enqueue(queue, enqueue_payload(5), NOW)
    queue.entries[0].state = "failed"
    enqueue(queue, enqueue_payload(5, title="renamed"), NOW)
    assert queue.entries[0].title == "renamed"


def test_live_same_head_enqueue_takes_the_new_title_without_an_event():
    queue = _queue()
    enqueue(queue, enqueue_payload(5), NOW)
    enqueue(queue, enqueue_payload(5, title="renamed"), NOW)
    entry = queue.entries[0]
    assert entry.title == "renamed" and len(entry.events) == 1 and entry.recheck is False


@pytest.mark.parametrize("reason, attempts, labels", [
    ("conflict", 0, []),
    ("conflict", RED_CAP - 1, []),  # judged on the attempts before this requeue counts one
    ("suite_red", RED_CAP, [NEEDS_OWNER]),
    ("conflict", RED_CAP, [NEEDS_OWNER]),  # cap label, code overwritten by a later conflict
])
def test_requeue_releases_only_the_hold_label(reason, attempts, labels):
    queue = _queue()
    queue.entries.append(make_entry(pr=5, state="failed", failure_reason=reason,
                                    attempts=attempts, labels=[NEEDS_OWNER]))
    enqueue(queue, enqueue_payload(5, sha=SHA2), NOW)
    assert (queue.entries[0].labels, queue.entries[0].failure_reason) == (labels, None)


@pytest.mark.parametrize("change", [
    {"pr": 0}, {"pr": "5"}, {"pr": True}, {"head_sha": SHA.upper()}, {"machine": "mac"},
    {"work_id": ""}, {"title": 5}, {"repo": "other"}, {"author": 3},
])
def test_invalid_fields_raise_value_error(change):
    queue = _queue()
    with pytest.raises(ValueError):
        enqueue(queue, {**enqueue_payload(5), **change}, NOW)
    assert queue.entries == []


def test_missing_title_raises():
    payload = enqueue_payload(5)
    del payload["title"]
    with pytest.raises(ValueError):
        enqueue(_queue(), payload, NOW)
