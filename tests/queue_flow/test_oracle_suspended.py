"""An oracle run lost to a sleeping Pro is re-run free, up to a bound."""
from __future__ import annotations

from claudekit.queue.oracle_store import OracleStore
from tests.queue_flow.helpers.fakes import NOW, make_entry
from tests.queue_flow.helpers.oracle_rig import PARENT, ent, entry, make, step


def finish(rig, exit_code=0, **flags):
    e = entry(rig)
    rig.pro.finish(e.run_id, e.nonce, e.staging_sha, exit_code, **flags)


def add_ready(rig):
    with rig.store.transaction("demo") as queue:
        queue.entries.append(make_entry(pr=900, head_sha="9" * 40, state="ready"))


def running_status(rig, state="running"):
    e = entry(rig)
    rig.pro.set_status(e.run_id, {"kind": "ok", "suite": {
        "nonce": e.nonce, "sha": e.staging_sha, "state": state}})


def suspend(rig):
    """Start (if pending), finish as suspended, judge without restarting."""
    step(rig)
    finish(rig, 1, suspended=True)
    return step(rig, allow_start=False)


def lose(rig):
    """Start (if pending), report a charged loss, judge without restarting."""
    step(rig)
    running_status(rig, "lost")
    step(rig, allow_start=False)


def test_suspended_run_requeues_free(tmp_path):
    rig = make(tmp_path)
    step(rig)
    run_id = entry(rig).run_id
    assert entry(rig).state == "running"
    finish(rig, 1, suspended=True)
    report = step(rig, allow_start=False)
    e = entry(rig)
    assert (e.state, e.tries, e.free_losses) == ("pending", [], 1)
    assert e.note == "Pro slept during the run"
    assert ("cancel", (run_id,)) in rig.pro.inner.calls
    assert f"oracle_free_loss:{PARENT}" in report.notes


def test_suspended_rerun_then_match(tmp_path):
    rig = make(tmp_path)
    suspend(rig)
    step(rig)
    e = entry(rig)
    assert (e.state, e.note, e.free_losses) == ("running", "", 1)
    assert len(rig.pro.started) == 2
    finish(rig, 0)
    step(rig)
    e = entry(rig)
    assert (e.state, e.tries) == ("match", [])


def test_free_losses_are_bounded(tmp_path):
    rig = make(tmp_path)
    for _ in range(3):
        suspend(rig)
    e = entry(rig)
    assert (e.free_losses, e.tries) == (3, [])
    suspend(rig)
    e = entry(rig)
    assert (e.tries, e.free_losses) == (["lost"], 3)
    assert (e.state, e.note) == ("pending", "free_loss_cap")
    lose(rig)
    lose(rig)
    e = entry(rig)
    assert e.state == "unresolved" and len(e.tries) == 3


def test_capped_losses_end_unresolved_with_reason(tmp_path):
    rig = make(tmp_path)
    for _ in range(6):
        suspend(rig)
    e = entry(rig)
    assert (e.state, e.tries, e.free_losses) == ("unresolved", ["lost"] * 3, 3)
    assert e.note == "free_loss_cap", "oracle_report shows the note as the unresolved reason"


def test_charged_loss_unchanged(tmp_path):
    rig = make(tmp_path)
    lose(rig)
    e = entry(rig)
    assert (e.tries, e.free_losses) == (["lost"], 0)


def test_yielding_entry_ignores_charge(tmp_path):
    rig = make(tmp_path)
    step(rig)
    running_status(rig)
    add_ready(rig)
    step(rig)
    assert entry(rig).state == "yielding"
    finish(rig, 1, suspended=True)
    step(rig, allow_start=False)
    e = entry(rig)
    assert (e.state, e.tries, e.free_losses) == ("pending", [], 0)


def test_retry_resets_free_losses(tmp_path):
    store = OracleStore(tmp_path / "oracle")
    journal = store.ensure("demo", NOW)
    journal.entries.append(ent(1, state="unresolved", tries=["lost"] * 3, free_losses=3))
    store.save(journal)
    assert store.retry("demo", journal.entries[0].parent_id, NOW, "owner")
    e = store.load("demo").entries[0]
    assert (e.state, e.tries, e.free_losses) == ("pending", [], 0)
