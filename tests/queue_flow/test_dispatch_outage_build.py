"""While the Pro is unreachable nothing is built, and a ``building`` batch is never charged."""

from __future__ import annotations

from tests.queue_flow.helpers.dispatch_fakes import Rig
from tests.queue_flow.helpers.outage_rig import offline, online, ready, suite


def start_unanswered(tmp_path):
    rig = Rig(tmp_path, [ready()])
    offline(rig, "start")
    rig.tick()
    assert [b.state for b in rig.queue().batches] == ["building"]
    return rig


def test_no_build_while_pro_unreachable(tmp_path):
    rig = Rig(tmp_path, [ready()])
    offline(rig)
    report = rig.tick()
    assert rig.queue().batches == []
    assert "push_batch" not in rig.git.calls and "fetch_trunk" not in rig.git.calls
    assert any("pro_unreachable" in note for note in report.notes)
    online(rig)
    assert rig.tick().started


def test_stale_reachable_stamp_does_not_block_a_build(tmp_path):
    rig = Rig(tmp_path, [ready()])
    with rig.store.transaction("demo") as queue:
        queue.stats.pro_reachable_at = "2026-12-20T01:00:00Z"
    assert rig.tick().started


def test_building_waits_while_unreachable(tmp_path):
    rig = start_unanswered(tmp_path)
    offline(rig, "status")
    rig.tick(700)
    queue = rig.queue()
    assert [b.state for b in queue.batches] == ["building"]
    assert queue.entries[0].attempts == 0


def test_building_never_started_requeues_free(tmp_path):
    rig = start_unanswered(tmp_path)
    rig.pause()  # no rebuild in the tick that gives up
    rig.tick(601)
    queue = rig.queue()
    assert [b.state for b in queue.batches] == ["cancelled"]
    assert queue.entries[0].attempts == 0


def test_building_that_did_start_is_adopted(tmp_path):
    rig = start_unanswered(tmp_path)
    suite(rig, "running")
    rig.tick(60)
    assert [b.state for b in rig.queue().batches] == ["testing"]
    suite(rig, "done", exit=0, duration_s=1215)
    rig.tick(60)
    assert [b.state for b in rig.queue().batches] == ["would_land"]


def test_building_ignores_another_runs_suite(tmp_path):
    rig = start_unanswered(tmp_path)

    def other(batch_id, _nonce):
        body = {"state": "running", "nonce": "not-ours", "sha": "d" * 40, "result": None}
        return {"ok": True, "kind": "ok", "verb": "status", "suite": body, "lock": None}

    rig.pro.replies["status"] = other
    rig.tick(60)
    queue = rig.queue()
    assert [b.state for b in queue.batches] == ["building"], "a foreign nonce must not be adopted"
    assert queue.entries[0].attempts == 0
