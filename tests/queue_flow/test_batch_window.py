"""Adaptive batch window: halve on a red batch, grow by one on a green one (W1-W8)."""
from __future__ import annotations

from typing import Optional

from claudekit.queue.batch_window import repo_cap, window
from claudekit.queue.schema_types import Batch, Queue, Stats
from tests.queue_flow.helpers.dispatch_fakes import make_cfg


def done(state: str, at: int, created_by: str = "dispatcher") -> Batch:
    """A batch with ``finished_at`` set; ``at`` orders the history."""
    stamp = f"2026-12-20T{at // 60:02d}:{at % 60:02d}:00Z"
    return Batch(id=f"b{at}", base_sha="a" * 40, staging_sha="b" * 40, members=[], state=state,
                 nonce="n", started_at=stamp, worktree="", finished_at=stamp,
                 created_by=created_by)


def history(*states: str) -> list:
    return [done(state, at) for at, state in enumerate(states)]


def queue(*states: str, median: Optional[int] = None) -> Queue:
    return Queue(repo="demo", batches=history(*states), stats=Stats(median_suite_s=median))


def test_w1_empty_history_gives_the_cap():
    assert window(4, []) == 4


def test_w2_red_halves_with_a_floor_of_one():
    assert window(4, history("red")) == 2
    assert window(4, history("red", "red")) == 1
    assert window(4, history("red", "red", "red")) == 1


def test_w3_green_grows_by_one_up_to_the_cap():
    states = ["red", "green", "green", "green"]
    assert [window(4, history(*states[:n])) for n in range(1, 5)] == [2, 3, 4, 4]


def test_w4_unfinished_states_and_bisect_batches_are_not_counted():
    batches = history("red", "cancelled", "building", "testing", "bisecting")
    assert window(4, batches) == 2
    assert window(4, batches + [done("red", 9, created_by="bisect")]) == 2


def test_w5_history_is_ordered_by_finished_at_not_by_list():
    assert window(4, [done("green", 2), done("red", 1)]) == 3


def test_w6_only_the_last_twenty_batches_count():
    states = ["red", "green"] + ["red", "green", "green"] * 6 + ["red"]
    assert len(states) == 21
    assert window(4, history(*states)) == 2


def test_w7_cap_reason_precedence(tmp_path):
    cfg = make_cfg(tmp_path)
    assert repo_cap(cfg, queue("red", median=481)) == (1, "slow_suite")
    assert repo_cap(cfg, queue("red", median=100)) == (2, "window")
    off = make_cfg(tmp_path, adaptive_window=0)
    assert repo_cap(off, queue("red", median=100)) == (4, "config")
    assert repo_cap(cfg, queue("green", "green")) == (4, "config")
    assert repo_cap(make_cfg(tmp_path, batch_cap=1), queue("red")) == (1, "config")


def test_w8_cancelled_batch_is_neither_red_nor_green():
    assert window(4, history("red", "cancelled")) == 2
