import multiprocessing
import os

from claudekit.queue.handlers import HANDLERS
from claudekit.queue.inbox import Inbox
from queue_flow.helpers.fakes import (
    NOW,
    FixedClock,
    drop_many,
    enqueue_payload,
    ingest_once,
    seq_uuid,
    tmp_store,
)

CTX = multiprocessing.get_context("spawn")


def _inbox(tmp_path, clock=None) -> Inbox:
    return Inbox(tmp_path / "inbox", clock or FixedClock(), seq_uuid())


def _run(targets) -> None:
    procs = [CTX.Process(target=fn, args=args) for fn, args in targets]
    for p in procs:
        p.start()
    for p in procs:
        p.join(120)
        assert p.exitcode == 0


def _event_ids(store):
    return [ev.id for e in store.load("demo").entries for ev in e.events]


def test_two_writers_100_drops_each_then_one_ingest(tmp_path):
    inbox_dir = str(tmp_path / "inbox")
    _run([(drop_many, (inbox_dir, 1000 * n, 100)) for n in (1, 2)])
    store = tmp_store(tmp_path)
    result = _inbox(tmp_path).ingest(store, HANDLERS)
    assert result == {"ingested": 200, "rejected": 0}
    assert len(store.load("demo").entries) == 200
    assert sorted(_event_ids(store)) == list(range(1, 201))
    assert list((tmp_path / "inbox").glob("*.json")) == []


def test_two_concurrent_ingesters_lose_and_double_nothing(tmp_path):
    inbox_dir = str(tmp_path / "inbox")
    state_dir = str(tmp_path / "state")
    drop_many(inbox_dir, 1, 200)
    results = CTX.Queue()
    _run([(ingest_once, (inbox_dir, state_dir, results)) for _ in range(2)])
    counts = [results.get(timeout=30) for _ in range(2)]
    assert sum(c["ingested"] for c in counts) == 200
    assert sum(c["rejected"] for c in counts) == 0
    store = tmp_store(tmp_path)
    assert len(store.load("demo").entries) == 200
    assert sorted(_event_ids(store)) == list(range(1, 201))


def test_tmp_files_ignored_when_fresh_swept_when_old(tmp_path):
    inbox = _inbox(tmp_path, FixedClock(NOW))
    inbox.dir.mkdir()
    fresh, old = inbox.dir / "a.json.tmp", inbox.dir / "b.json.tmp"
    fresh.write_text("{")
    old.write_text("{")
    os.utime(old, (NOW.timestamp() - 7200,) * 2)
    os.utime(fresh, (NOW.timestamp() - 60,) * 2)
    result = inbox.ingest(tmp_store(tmp_path), HANDLERS)
    assert result == {"ingested": 0, "rejected": 0}
    assert fresh.exists() and not old.exists()


def test_drop_then_ingest_enqueues(tmp_path):
    inbox = _inbox(tmp_path)
    inbox.drop("enqueue", enqueue_payload(7))
    store = tmp_store(tmp_path)
    assert inbox.ingest(store, HANDLERS)["ingested"] == 1
    assert store.load("demo").entries[0].pr == 7
