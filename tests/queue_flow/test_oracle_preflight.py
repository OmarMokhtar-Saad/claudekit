"""Preflight: a Pro suite timeout that is too low for the real batches is reported early."""
from __future__ import annotations

import json

from claudekit.queue.oracle_preflight import FLOOR_S, check_timeout
from claudekit.queue.schema_types import Batch, Queue


def batch(n, minutes):
    return Batch(id=f"b-20261220-{n:06x}", base_sha="b" * 40, staging_sha="a" * 40, members=[],
                 state="would_land", nonce="n" * 32, started_at="2026-12-20T10:00:00Z",
                 worktree="", finished_at=f"2026-12-20T{10 + minutes // 60:02d}:{minutes % 60:02d}:00Z")


def queue_of(minutes_list):
    queue = Queue(repo="demo")
    queue.batches = [batch(n, m) for n, m in enumerate(minutes_list)]
    return queue


def cfg(tmp_path, seconds):
    path = tmp_path / "runner.json"
    path.write_text(json.dumps({"repo_dir": str(tmp_path), "suite_timeout_s": seconds}))
    return path


def test_default_timeout_against_fifty_minute_batches_names_both_numbers(tmp_path):
    res = check_timeout(cfg(tmp_path, 1800), queue_of([50, 50, 50]))
    assert not res.ok and (res.required_s, res.configured_s) == (4500, 1800)
    assert "4500" in res.reason and "1800" in res.reason


def test_a_generous_timeout_is_ok(tmp_path):
    assert check_timeout(cfg(tmp_path, 7200), queue_of([50, 50, 50])).ok


def test_no_runner_config_is_skipped_not_failed(tmp_path):
    res = check_timeout(tmp_path / "missing.json", queue_of([50] * 4))
    assert res.ok and "no runner config" in res.reason


def test_fewer_than_three_batches_use_the_floor_alone(tmp_path):
    res = check_timeout(cfg(tmp_path, 2800), queue_of([120, 120]))
    assert res.ok and res.required_s == FLOOR_S == 2800


def test_a_malformed_config_is_reported_never_raised(tmp_path):
    bad = tmp_path / "runner.json"
    bad.write_text("{not json")
    res = check_timeout(bad, queue_of([]))
    assert not res.ok and res.reason
