"""A Pro that slept shows one stale lease, or a suspended result; neither costs an attempt."""

from __future__ import annotations

from datetime import timedelta

from tests.queue_flow.helpers.fakes import NOW
from tests.queue_flow.helpers.lease_rig import reply, started
from tests.queue_flow.helpers.outage_rig import offline


def woken(tmp_path):
    """One good sighting, a 300 s outage, then a running reply whose lease is over 60 s stale."""
    rig = started(tmp_path)
    reply(rig, "running")
    rig.tick(10)
    assert rig.queue().batches[0].state == "testing"
    offline(rig, "status")
    rig.tick(300)
    reply(rig, "running", lock=NOW + timedelta(seconds=100))
    return rig


def test_expired_lease_on_first_contact_after_outage_waits(tmp_path):
    rig = woken(tmp_path)
    rig.tick(10)
    queue = rig.queue()
    assert queue.batches[0].state == "testing" and queue.entries[0].attempts == 0
    reply(rig, "running", lock=NOW + timedelta(seconds=900))
    rig.tick(10)
    assert rig.queue().batches[0].state == "testing"


def test_lease_still_stale_at_second_sighting_is_lost(tmp_path):
    rig = woken(tmp_path)
    rig.tick(10)
    assert rig.queue().batches[0].state == "testing"
    rig.tick(10)
    queue = rig.queue()
    assert queue.batches[0].state == "cancelled" and queue.entries[0].attempts == 1


def test_suspended_result_requeues_free(tmp_path):
    rig = started(tmp_path)
    reply(rig, "done", exit=125, suspended=True, infra_fault=True, failed_tests=[])
    rig.tick(10)
    queue = rig.queue()
    entry = queue.entries[0]
    assert queue.batches[0].state == "cancelled"
    assert entry.attempts == 0 and "needs-owner" not in entry.labels
    assert any("Pro slept" in (event.note or "") for event in entry.events)
