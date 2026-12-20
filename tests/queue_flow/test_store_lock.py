import multiprocessing

from queue_flow.helpers.fakes import hold_lock, make_entry, tmp_store, try_lock

CTX = multiprocessing.get_context("spawn")


def test_second_writer_times_out_then_succeeds_after_release(tmp_path):
    root = str(tmp_path / "state")
    held, release, results = CTX.Event(), CTX.Event(), CTX.Queue()
    holder = CTX.Process(target=hold_lock, args=(root, held, release))
    holder.start()
    try:
        assert held.wait(30)
        b = CTX.Process(target=try_lock, args=(root, results))
        b.start()
        assert results.get(timeout=30) == "timeout"
        b.join(30)
    finally:
        release.set()
        holder.join(30)
    c = CTX.Process(target=try_lock, args=(root, results))
    c.start()
    assert results.get(timeout=30) == "locked"
    c.join(30)


def test_mutating_transaction_returns_without_self_deadlock(tmp_path):
    store = tmp_store(tmp_path)
    with store.transaction("demo", timeout=5) as queue:
        queue.entries.append(make_entry())
    with store.transaction("demo", timeout=5) as queue:
        assert len(queue.entries) == 1
