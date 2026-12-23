"""Dry-run request and run store (C4, C5) and the inbox handler (C6)."""
from __future__ import annotations

from datetime import timedelta

import pytest

from claudekit.queue.dry_run_store import DryRunStore, make_handler
from claudekit.queue.schema_types import Queue
from queue_flow.helpers.fakes import NOW, SHA, SHA2


def _put(store, pr=7, repo="demo", after=0.0):
    make_handler(store, [repo])(Queue(repo=repo), {"repo": repo, "pr": pr, "head_sha": SHA},
                                NOW + timedelta(seconds=after))
    return next(r for r in store.requests(repo) if r["pr"] == pr)


def test_requests_ignore_another_repo_sharing_the_prefix(tmp_path):
    store = DryRunStore(tmp_path)
    _put(store, pr=1, repo="demo")
    _put(store, pr=2, repo="demo--1")
    assert [r["pr"] for r in store.requests("demo")] == [1]


def test_requests_are_oldest_first_and_skip_corrupt_files(tmp_path):
    store = DryRunStore(tmp_path)
    _put(store, pr=9)
    _put(store, pr=3, after=5)
    (tmp_path / "requests" / "demo--4.json").write_text("{nope", encoding="utf-8")
    assert [r["pr"] for r in store.requests("demo")] == [9, 3]


@pytest.mark.parametrize("op", ["drop", "put_back"])
def test_newer_request_survives_the_old_one(tmp_path, op):
    store = DryRunStore(tmp_path)
    old = _put(store)
    new = _put(store, after=0.5)  # same sha, same whole second
    if op == "drop":
        store.drop_request("demo", 7, old["requested_at"], old["head_sha"])
    else:
        store.put_back(dict(old, tries=2))
    assert store.requests("demo") == [new]


def test_put_back_writes_when_absent_or_same_identity(tmp_path):
    store = DryRunStore(tmp_path)
    old = _put(store)
    store.put_back(dict(old, tries=1))
    assert store.requests("demo")[0]["tries"] == 1
    store.drop_request("demo", 7, old["requested_at"], old["head_sha"])
    assert store.requests("demo") == []
    store.put_back(dict(old, tries=2))
    assert store.requests("demo")[0]["tries"] == 2


def test_run_round_trip_and_corrupt_reads_as_absent(tmp_path):
    store = DryRunStore(tmp_path)
    assert store.load_run("demo") is None
    store.save_run("demo", {"pr": 7, "state": "building"})
    assert store.load_run("demo") == {"pr": 7, "state": "building"}
    (tmp_path / "demo.run.json").write_text("[1]", encoding="utf-8")
    assert store.load_run("demo") is None
    store.drop_run("demo")
    store.drop_run("demo")
    assert not (tmp_path / "demo.run.json").exists()


@pytest.mark.parametrize("repo,patch", [
    ("other", {"repo": "other"}),
    ("demo", {"repo": "x"}),
    ("demo", {"pr": True}),
    ("demo", {"pr": 0}),
    ("demo", {"pr": "7"}),
    ("demo", {"head_sha": "abc"}),
    ("demo", {"head_sha": SHA + "\n"}),
])
def test_forged_item_is_rejected(tmp_path, repo, patch):
    store = DryRunStore(tmp_path)
    payload = {"repo": "demo", "pr": 7, "head_sha": SHA, **patch}
    with pytest.raises(ValueError):
        make_handler(store, ["demo"])(Queue(repo=repo), payload, NOW)
    assert not list(tmp_path.rglob("*.json"))


def test_payload_counters_and_extra_keys_are_ignored(tmp_path):
    store = DryRunStore(tmp_path)
    make_handler(store, ["demo"])(Queue(repo="demo"), {
        "repo": "demo", "pr": 7, "head_sha": SHA2, "tries": 9, "losses": 9,
        "requested_at": "x", "extra": 1}, NOW)
    assert store.requests("demo") == [{
        "repo": "demo", "pr": 7, "head_sha": SHA2, "tries": 0, "losses": 0,
        "requested_at": "2026-12-20T12:00:00.000000Z"}]
