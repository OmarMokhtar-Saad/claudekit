import json
import os

import pytest

from claudekit.queue.schema import to_dict
from claudekit.queue.store import Store, StoreError
from queue_flow.helpers.fakes import NOW, FixedClock, make_entry, tmp_store


def _commit(store: Store) -> bytes:
    with store.transaction("demo") as queue:
        queue.entries.append(make_entry())
    return store.path("demo").read_bytes()


def test_missing_file_gives_empty_queue_and_creates_nothing(tmp_path):
    store = tmp_store(tmp_path)
    assert store.load("demo").entries == []
    assert not store.root.exists()


def test_commit_then_load_equal(tmp_path):
    store = tmp_store(tmp_path)
    _commit(store)
    assert store.load("demo").entries[0].pr == 1


def test_exception_inside_transaction_leaves_file_unchanged(tmp_path):
    store = tmp_store(tmp_path)
    before = _commit(store)
    with pytest.raises(RuntimeError):
        with store.transaction("demo") as queue:
            queue.entries.clear()
            raise RuntimeError("boom")
    assert store.path("demo").read_bytes() == before
    assert not list(store.root.glob("*.tmp-*"))


def test_corrupt_and_version2_files_refused_untouched(tmp_path):
    store = tmp_store(tmp_path)
    store.root.mkdir()
    store.path("bad").write_bytes(b"{not json")
    store.path("v2").write_text(json.dumps(dict(to_dict(store.load("v2")), version=2)))
    for repo in ("bad", "v2"):
        before = store.path(repo).read_bytes()
        with pytest.raises(StoreError):
            store.load(repo)
        with pytest.raises(StoreError):
            with store.transaction(repo):
                pass
        assert store.path(repo).read_bytes() == before


@pytest.mark.parametrize("repo", ["../x", "..", ".", "a/b", ""])
def test_hostile_repo_refused(tmp_path, repo):
    with pytest.raises(StoreError):
        tmp_store(tmp_path).path(repo)


def test_sweep_tmp_removes_old_keeps_fresh(tmp_path):
    store = tmp_store(tmp_path, FixedClock(NOW))
    store.root.mkdir()
    old, fresh = store.root / "demo.json.tmp-1", store.root / "demo.json.tmp-2"
    old.write_text("x")
    fresh.write_text("x")
    stamp = NOW.timestamp()
    os.utime(old, (stamp - 7200, stamp - 7200))
    os.utime(fresh, (stamp - 60, stamp - 60))
    assert store.sweep_tmp() == 1
    assert not old.exists() and fresh.exists()


def test_repos_skips_dotfiles_tmp_and_log(tmp_path):
    store = tmp_store(tmp_path)
    _commit(store)
    (store.root / "log.jsonl").write_text("")
    (store.root / ".hidden.json").write_text("{}")
    assert store.repos() == ["demo"]
