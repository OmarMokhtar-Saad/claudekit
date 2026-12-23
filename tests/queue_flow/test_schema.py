import copy

import pytest

from claudekit.queue import checks
from claudekit.queue.schema import SchemaError, queue_from_dict, to_dict
from claudekit.queue.schema_types import Queue
from queue_flow.helpers.fakes import NOW, SHA, make_entry


def _queue() -> Queue:
    queue = Queue(repo="demo")
    entry = make_entry()
    queue.entries.append(entry)
    checks.append_event(queue, entry, "queued", "enqueued", NOW)
    return queue


def test_round_trip():
    queue = _queue()
    assert queue_from_dict(to_dict(queue)) == queue


@pytest.mark.parametrize("mutate, text", [
    (lambda d: d.update(version=2), "version"),
    (lambda d: d["entries"][0].update(head_sha="xyz"), "40 lowercase hex"),
    (lambda d: d["entries"][0].update(state="weird"), "unknown value"),
    (lambda d: d["entries"][0].pop("title"), "missing required key title"),
    (lambda d: d.update(repo="../x"), "valid repo"),
    (lambda d: d["entries"][0].update(pr="1"), "wrong type"),
    (lambda d: d["entries"][0].update(pr=True), "wrong type"),
    (lambda d: d["entries"][0].update(approved_sha="abc"), "approved_sha: not 40 lowercase hex"),
    (lambda d: d["entries"][0].update(approved_sha=""), "approved_sha: not 40 lowercase hex"),
    (lambda d: d["entries"][0].update(recheck="yes"), "wrong type"),
])
def test_schema_errors(mutate, text):
    data = copy.deepcopy(to_dict(_queue()))
    mutate(data)
    with pytest.raises(SchemaError, match=text):
        queue_from_dict(data)


def test_approval_fields_round_trip_and_default_when_absent():
    queue = _queue()
    queue.entries[0].approved_sha, queue.entries[0].recheck = SHA, True
    data = to_dict(queue)
    assert queue_from_dict(data) == queue
    del data["entries"][0]["approved_sha"], data["entries"][0]["recheck"]
    old = queue_from_dict(data).entries[0]
    assert old.approved_sha is None and old.recheck is False


def test_title_capped_at_200():
    data = to_dict(_queue())
    data["entries"][0]["title"] = "x" * 500
    assert len(queue_from_dict(data).entries[0].title) == 200


def test_control_characters_stripped_from_title_and_note():
    data = to_dict(_queue())
    data["entries"][0]["title"] = "\x1b[31mred\x07\x9b\nline"
    data["entries"][0]["events"][0]["note"] = "a\x1b[0mb\tc\x85"
    loaded = queue_from_dict(data)
    assert loaded.entries[0].title == "[31mredline"
    assert loaded.entries[0].events[0].note == "a[0mbc"


def test_required_keys_are_fields_without_default():
    data = to_dict(_queue())
    assert data["entries"][0]["head_sha"] == SHA
    del data["stats"]
    with pytest.raises(SchemaError, match="stats"):
        queue_from_dict(data)


def test_events_trimmed_to_200_with_repo_wide_ids():
    queue = Queue(repo="demo")
    entry = make_entry()
    queue.entries.append(entry)
    for _ in range(250):
        checks.append_event(queue, entry, "queued", "n", NOW)
    assert len(entry.events) == 200
    assert entry.events[-1].id == 250
