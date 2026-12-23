"""``ck queue status`` and the over-20-min reason name what is holding a repo."""
from __future__ import annotations

from argparse import Namespace
from datetime import timedelta

from claudekit.cli.queue import status
from claudekit.queue import alerts
from claudekit.queue.schema import queue_from_dict, to_dict
from claudekit.queue.schema_types import Queue
from claudekit.queue.store import Store
from tests.queue_flow.helpers.fakes import NOW, make_entry

SINCE = "2026-12-20T11:00:00Z"


def iso(seconds_ago: int) -> str:
    return (NOW - timedelta(seconds=seconds_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def out_of(tmp_path, capsys, queue: Queue, as_json: bool = False) -> str:
    store = Store(tmp_path, lambda: NOW)
    store._write_unlocked(queue)
    args = Namespace(repo=None, json=as_json)
    assert status.status(store, args, False, now=NOW) == 0
    return capsys.readouterr().out


def held(state: str, reason: str = "run lost") -> dict:
    return {"state": state, "since": SINCE, "reason": reason}


def test_each_pause_line_shows_on_an_empty_queue(tmp_path, capsys):
    cases = [
        (Queue("demo", paused=True), "demo: paused by owner (typed /queue pause)"),
        (Queue("demo", outage=held("suspect")),
         f"demo: runner check since {SINCE}: run lost"),
        (Queue("demo", outage=held("outage")),
         f"demo: paused, runner outage since {SINCE}: run lost"),
        (Queue("demo", actions_down_at=iso(1799)),
         f"demo: CI held, GitHub Actions unhealthy (seen {iso(1799)})"),
    ]
    for i, (queue, line) in enumerate(cases):
        out = out_of(tmp_path / str(i), capsys, queue)
        assert out.splitlines() == [line, "queue empty"]


def test_stale_ci_sighting_and_healthy_queue_print_nothing_extra(tmp_path, capsys):
    out = out_of(tmp_path, capsys, Queue("demo", actions_down_at=iso(1800)))
    assert out == "queue empty\n"


def test_owner_pause_and_outage_together_keep_entries(tmp_path, capsys):
    queue = Queue("demo", paused=True, outage=held("outage"), entries=[make_entry()])
    lines = out_of(tmp_path, capsys, queue).splitlines()
    assert lines[0].startswith("demo: paused by owner")
    assert lines[1].startswith("demo: paused, runner outage since")
    assert lines[2] == "demo #1 queued t"


def test_json_keeps_its_list_shape(tmp_path, capsys):
    queue = Queue("demo", paused=True, outage=held("outage"))
    assert out_of(tmp_path, capsys, queue, as_json=True) == "[]\n"


def test_hostile_reason_stays_one_clean_line(tmp_path, capsys):
    reason = "bad\x1b[31m\nfake: line" + "x" * 500
    out = out_of(tmp_path, capsys, Queue("demo", outage=held("outage", reason)))
    first, last = out.splitlines()
    assert "\x1b" not in first and len(first) < 320 and last == "queue empty"


def test_reason_for_names_the_outage_after_owner_pause():
    entry = make_entry()
    queue = Queue("demo", outage=held("outage"))
    assert alerts.reason_for(queue, entry, NOW, 60) == "runner_outage"
    queue.outage = held("suspect")
    assert alerts.reason_for(queue, entry, NOW, 60) == "waiting_for_suite"
    queue.outage = {}
    assert alerts.reason_for(queue, entry, NOW, 60) == "runner_outage"
    queue.paused = True
    assert alerts.reason_for(queue, entry, NOW, 60) == "paused"


def test_outage_fields_round_trip_and_default_when_absent():
    queue = Queue("demo", outage=held("outage"), actions_down_at=SINCE)
    back = queue_from_dict(to_dict(queue))
    assert (back.outage, back.actions_down_at) == (queue.outage, SINCE)
    raw = to_dict(Queue("demo"))
    del raw["outage"], raw["actions_down_at"]
    old = queue_from_dict(raw)
    assert old.outage is None and old.actions_down_at is None
