"""The breaker state machine: load, trip, verdict, due and the canary run transitions."""
from __future__ import annotations

from datetime import timedelta

import pytest

from claudekit.queue import outage
from claudekit.queue.schema_types import Queue
from tests.queue_flow.helpers.fakes import NOW

LATER = NOW + timedelta(seconds=60)
STAMP, LATER_STAMP = "2026-12-20T12:00:00Z", "2026-12-20T12:01:00Z"
ONE = {"pr": 1, "head_sha": "a" * 40}
RUN = ("b-20261220-abc123", "b" * 40, "c" * 32)
BASE = {"state": "suspect", "since": "", "reason": "", "probes": 0, "suspects": []}


def tripped(why="run lost"):
    queue = Queue("demo")
    outage.trip(queue, NOW, why, [ONE], "batch")
    return queue


def test_healthy_queue_is_closed():
    queue = Queue("demo")
    assert outage.load(queue) is None and not outage.is_open(queue)
    assert not outage.due(queue, NOW, 900)


def test_trip_dedupes_keeps_first_since_and_caps_reason():
    queue = tripped(why="x" * 500)
    outage.trip(queue, LATER, "again", [ONE, {"pr": 1, "head_sha": "d" * 40}], "bisect")
    record = outage.load(queue)
    assert (record["state"], record["since"]) == ("suspect", STAMP)
    assert record["reason"] == "x" * outage.REASON_CAP
    assert [s["via"] for s in record["suspects"]] == ["batch", "bisect"]


def test_fault_confirms_the_outage_and_charges_nobody():
    queue = tripped()
    outage.new_run(queue, NOW, *RUN)
    outage.canary_failed(queue, LATER, "exit 1")
    record = outage.load(queue)
    assert (record["state"], record["run"], record["suspects"]) == ("outage", None, [])
    assert (record["probe_at"], record["probes"]) == (LATER_STAMP, 1)
    outage.trip(queue, LATER, "more", [], "batch")
    assert outage.load(queue)["state"] == "outage"


@pytest.mark.parametrize("raw", [
    {}, "junk", dict(BASE, state="nope"), dict(BASE, probes=True), dict(BASE, run={}),
    dict(BASE, suspects=[{"pr": True, "head_sha": "a", "via": "batch"}]),
])
def test_garbled_record_is_an_outage_without_suspects(raw):
    record = outage.load(Queue("demo", outage=raw))
    assert (record["state"], record["suspects"], record["run"]) == ("outage", [], None)


@pytest.mark.parametrize("result,passes", [
    ({"exit": 0}, True), ({"exit": 0, "quarantined_failed": []}, True),
    ({"exit": 1}, False), ({"exit": False}, False), ({"exit": "0"}, False), ({}, False),
    (None, False), ({"exit": 0, "infra_fault": True}, False),
    ({"exit": 0, "suspended": True}, False),
    ({"exit": 0, "quarantined_failed": ["t::x"]}, False),
])
def test_canary_verdict(result, passes):
    assert outage.healthy(result) is passes


def test_due_at_once_when_suspect_and_after_the_interval_in_outage():
    queue = tripped()
    assert outage.due(queue, NOW, 900)
    outage.canary_failed(queue, NOW, "exit 1")
    assert not outage.due(queue, NOW + timedelta(seconds=899), 900)
    assert outage.due(queue, NOW + timedelta(seconds=900), 900)


def test_run_is_created_asked_reasked_and_dropped():
    queue = tripped()
    outage.new_run(queue, NOW, *RUN)
    record = outage.load(queue)
    assert (record["probes"], record["run"]["asked"], record["run"]["id"]) == (1, False, RUN[0])
    outage.asked(queue, LATER)
    run = outage.load(queue)["run"]
    assert (run["asked"], run["asked_at"]) == (True, LATER_STAMP)
    outage.reask(queue)
    run = outage.load(queue)["run"]
    assert (run["asked"], run["asked_at"], run["nonce"]) == (False, None, RUN[2])
    outage.drop_run(queue, LATER)
    record = outage.load(queue)
    assert (record["run"], record["probe_at"], record["probes"]) == (None, LATER_STAMP, 1)
    assert record["suspects"][0]["pr"] == 1
