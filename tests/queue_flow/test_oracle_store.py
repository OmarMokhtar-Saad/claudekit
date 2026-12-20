"""Oracle journal store: round trip, damage handling, restart, retry, prune."""
from __future__ import annotations

from datetime import timedelta

import pytest

from claudekit.queue.oracle_store import MAX_FILE, OracleStore, OracleStoreError, prune
from claudekit.queue.oracle_types import OracleEntry
from tests.queue_flow.helpers.fakes import NOW


def _entry(pid="b-20261220-aaaaaa", **kw):
    base = dict(parent_id=pid, staging_sha="a" * 40, base_sha="b" * 40, members=[],
                seed="seed", would_land_at="2026-12-20T00:00:00Z")
    base.update(kw)
    return OracleEntry(**base)


def test_round_trip_is_atomic(tmp_path):
    store = OracleStore(tmp_path)
    journal = store.ensure("demo", NOW)
    journal.entries.append(_entry())
    store.save(journal)
    assert store.load("demo").entries[0].parent_id == "b-20261220-aaaaaa"
    assert not list(tmp_path.glob("*.tmp"))
    assert store.load("other") is None


def test_corrupt_and_oversize_raise_never_empty(tmp_path):
    store = OracleStore(tmp_path)
    (tmp_path / "demo.json").write_text("{not json")
    with pytest.raises(OracleStoreError):
        store.load("demo")
    (tmp_path / "demo.json").write_text(" " * (MAX_FILE + 1))
    with pytest.raises(OracleStoreError):
        store.load("demo")


@pytest.mark.parametrize("name", ["../x", "a/b", "", ".hidden", "a b"])
def test_bad_repo_name_refused(tmp_path, name):
    with pytest.raises(OracleStoreError):
        OracleStore(tmp_path).load(name)


def test_restart_keeps_entries_moves_since(tmp_path):
    store = OracleStore(tmp_path)
    journal = store.ensure("demo", NOW)
    journal.entries.append(_entry(state="mismatch"))
    store.save(journal)
    later = NOW + timedelta(days=2)
    out = store.restart("demo", later, {"counted": 4, "mismatches": 1, "ci_failed": 0}, "owner")
    assert len(out.entries) == 1 and out.since > journal.since
    row = out.restarts[0]
    assert row["kind"] == "restart" and row["mismatches"] == 1 and row["by"] == "owner"


def test_retry_rules(tmp_path):
    store = OracleStore(tmp_path)
    journal = store.ensure("demo", NOW)
    journal.entries += [
        _entry("b-20261220-000001", state="unresolved", tries=["x"], attempts=2, confirming=True),
        _entry("b-20261220-000002", state="match", ci_verdict="unknown"),
        _entry("b-20261220-000003", state="match", ci_verdict="ok"),
    ]
    store.save(journal)
    assert store.retry("demo", "b-20261220-000001", NOW, "owner")
    assert store.retry("demo", "b-20261220-000002", NOW, "owner")
    assert not store.retry("demo", "b-20261220-000003", NOW, "owner")
    assert not store.retry("demo", "b-20261220-ffffff", NOW, "owner")
    got = {e.parent_id[-1]: e for e in store.load("demo").entries}
    assert got["1"].state == "pending" and got["1"].tries == [] and got["1"].attempts == 2
    assert got["1"].confirming is True
    assert got["2"].ci_verdict == "pending"
    assert [r["kind"] for r in store.load("demo").restarts] == ["retry", "retry"]


def test_prune_keeps_entries_inside_epoch(tmp_path):
    store = OracleStore(tmp_path)
    journal = store.ensure("demo", NOW)
    old = _entry("b-20261220-000001", state="match", would_land_at="2020-01-01T00:00:00Z",
                 decided_at="2020-01-01T00:00:00Z")
    fresh = _entry("b-20261220-000002", state="match", would_land_at="2030-01-01T00:00:00Z",
                   decided_at="2020-01-01T00:00:00Z")
    pending = _entry("b-20261220-000003", would_land_at="2020-01-01T00:00:00Z")
    journal.entries += [old, fresh, pending]
    assert prune(journal, NOW + timedelta(days=100)) == 1
    assert {e.parent_id[-1] for e in journal.entries} == {"2", "3"}
