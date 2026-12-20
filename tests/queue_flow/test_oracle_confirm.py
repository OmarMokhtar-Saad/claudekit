"""OD1: a first real failure is re-run once on a new id; two failures mismatch, a pass is a flake."""
from __future__ import annotations

from tests.queue_flow.helpers.oracle_rig import PARENT, entry, make, step


def finish(rig, code=0, **flags):
    e = next(x for x in rig.journal.load("demo").entries if x.state == "running")
    rig.pro.finish(e.run_id, e.nonce, e.staging_sha, code, **flags)


def test_first_failure_is_not_a_verdict(tmp_path):
    rig = make(tmp_path)
    step(rig)
    finish(rig, 1, failed_tests=["t::a"])
    step(rig, allow_start=False)
    e = entry(rig)
    assert (e.state, e.confirming, e.tries) == ("pending", True, [])
    assert e.first_fail["failed_tests"] == ["t::a"] and e.first_fail["exit"] == 1


def test_confirm_failure_is_a_mismatch_with_both_failure_sets(tmp_path):
    rig = make(tmp_path)
    step(rig)
    finish(rig, 1, failed_tests=["t::a"])
    step(rig)
    assert len(set(rig.pro.started)) == 2  # StrictProPort accepted the new id
    finish(rig, 1, failed_tests=["t::b"])
    step(rig)
    e = entry(rig)
    assert e.state == "mismatch" and e.failed_tests == ["t::b"]
    assert e.first_fail["failed_tests"] == ["t::a"]


def test_confirm_pass_is_a_flake_match(tmp_path):
    rig = make(tmp_path)
    step(rig)
    finish(rig, 1, failed_tests=["t::a"])
    step(rig)
    finish(rig, 0)
    report = step(rig)
    e = entry(rig)
    assert e.state == "match" and e.flake is True
    assert f"oracle_flake:{PARENT}" in report.notes


def test_infra_during_confirm_charges_and_keeps_confirming(tmp_path):
    rig = make(tmp_path)
    step(rig)
    finish(rig, 1)
    step(rig)
    finish(rig, 124)
    step(rig, allow_start=False)
    e = entry(rig)
    assert (e.state, e.confirming, e.tries) == ("pending", True, ["infra"])


def test_confirm_entries_start_before_older_pending_entries(tmp_path):
    rig = make(tmp_path, ("b-20261220-aaaaaa", "b-20261220-bbbbbb"))
    with rig.store.transaction("demo") as queue:
        queue.batches[1].finished_at = "2026-12-20T11:55:00Z"
    step(rig)
    finish(rig, 1)  # first entry fails; the younger one is pending
    step(rig, allow_start=False)
    assert [e.confirming for e in rig.journal.load("demo").entries] == [True, False]
    step(rig)
    assert entry(rig, 0).state == "running" and entry(rig, 1).state == "pending"


def test_unresolved_while_confirming_keeps_first_fail(tmp_path):
    rig = make(tmp_path)
    step(rig)
    finish(rig, 1, failed_tests=["t::a"])
    for _ in range(3):
        step(rig)
        finish(rig, 124)
    step(rig)
    e = entry(rig)
    assert e.state == "unresolved" and e.first_fail["failed_tests"] == ["t::a"]


def test_yield_during_confirm_keeps_confirming_and_reruns_on_a_new_id(tmp_path):
    rig = make(tmp_path)
    step(rig)
    finish(rig, 1)
    step(rig)
    e = entry(rig)
    rig.pro.set_status(e.run_id, {"kind": "ok", "suite": {
        "nonce": e.nonce, "sha": e.staging_sha, "state": "running"}})
    from tests.queue_flow.helpers.fakes import make_entry
    with rig.store.transaction("demo") as queue:
        queue.entries.append(make_entry(pr=900, head_sha="9" * 40, state="ready"))
    step(rig)
    assert entry(rig).state == "yielding" and entry(rig).confirming is True
    rig.pro.finish(e.run_id, e.nonce, e.staging_sha, 143, cancelled=True)
    with rig.store.transaction("demo") as queue:
        queue.entries.pop()
    step(rig)
    e2 = entry(rig)
    assert e2.state == "running" and e2.confirming is True and e2.run_id != e.run_id
