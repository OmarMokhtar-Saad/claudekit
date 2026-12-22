"""An ``infra_fault`` result is never red: the dispatcher requeues, bisect aborts."""
from __future__ import annotations

from datetime import timedelta

from claudekit.queue.checks import iso_utc
from claudekit.queue.dispatch_reconcile import Waits, judge
from claudekit.queue.schema_types import Batch
from tests.queue_flow.helpers.bisect_rig import BASE, BID, NONCE, STAGING, Rig, bad_pr
from tests.queue_flow.helpers.dispatch_fakes import Rig as DispatchRig
from tests.queue_flow.helpers.fakes import NOW, make_entry

FAULT = {"exit": 3, "infra_fault": True, "failed_tests": []}


def judged(result):
    batch = Batch(id=BID, base_sha=BASE, staging_sha=STAGING, state="testing", nonce=NONCE,
                  members=[], started_at=iso_utc(NOW), worktree="")
    suite = {"state": "done", "nonce": NONCE, "sha": STAGING, "result": result}
    return judge(batch, {"ok": True, "kind": "ok", "suite": suite}, None, NOW, Waits.of(600))


def test_judge_infra_fault_is_lost_not_red():
    verdict = judged(FAULT)
    assert (verdict.kind, verdict.fresh, verdict.result) == ("lost", True, FAULT)


def test_judge_exit_125_without_the_flag_is_still_red():
    assert judged({"exit": 125, "failed_tests": []}).kind == "red"


def test_judge_green_and_red_unchanged():
    assert judged({"exit": 0}).kind == "green"
    assert judged({"exit": 1}).kind == "red"
    assert judged({"exit": 0, "infra_fault": False}).kind == "green"


def test_bisect_infra_fault_aborts_instead_of_blaming_a_member(tmp_path):
    rig = Rig(tmp_path)
    rig.pro.exit_for = bad_pr(1, rig.git)  # every run that holds PR 1 is non-zero
    status = rig.pro.status

    def faulty(batch_id, nonce=None):
        reply = status(batch_id, nonce)
        failing = reply.get("failing")
        if batch_id != BID and failing and failing["result"]:
            failing["result"]["infra_fault"] = True
        return reply

    rig.pro.status = faulty
    assert rig.run().kind == "aborted"
    assert rig.queue().batches[0].state == "cancelled"
    for pr in (1, 2, 3, 4):
        entry = rig.entry(pr)
        assert (entry.state, entry.batch_id, entry.attempts) == ("ready", None, 1)
        assert entry.failure_reason is None
        assert "infrastructure fault" in entry.events[-1].note


def test_infra_fault_requeues_members_with_attempts_charged(tmp_path):
    entries = [make_entry(pr=pr, state="ready", ready_at="2026-12-20T11:00:00Z")
               for pr in (1, 2)]
    rig = DispatchRig(tmp_path, entries)
    assert rig.tick().started
    rig.pause()

    def status(batch_id, _nonce):
        batch = rig.queue().batches[-1]
        suite = {"state": "done", "nonce": batch.nonce, "sha": batch.staging_sha,
                 "result": dict(FAULT)}
        held = {"batch_id": batch_id, "lease_until": iso_utc(NOW + timedelta(minutes=5))}
        return {"ok": True, "kind": "ok", "verb": "status", "suite": suite, "lock": held}

    rig.pro.replies["status"] = status
    rig.tick(10)
    queue = rig.queue()
    assert queue.batches[0].state == "cancelled"
    for entry in queue.entries:
        assert (entry.state, entry.batch_id, entry.attempts) == ("ready", None, 1)
    assert [verb for verb, _ in rig.pro.calls].count("cancel") == 1
