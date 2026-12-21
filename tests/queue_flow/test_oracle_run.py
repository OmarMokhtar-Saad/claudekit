"""Oracle run verdicts: match, infra retries, timeouts, lost runs and cleanup of every run id."""
from __future__ import annotations

from claudekit.queue.oracle_types import oracle_id
from tests.queue_flow.helpers.oracle_rig import PARENT, entry, make, step


def finish(rig, exit_code=0, **flags):
    e = entry(rig)
    rig.pro.finish(e.run_id, e.nonce, e.staging_sha, exit_code, **flags)


def test_green_run_is_a_match_on_the_original_sha(tmp_path):
    rig = make(tmp_path)
    step(rig)
    e = entry(rig)
    assert e.state == "running" and e.run_id == oracle_id(PARENT, 0) and e.attempts == 1
    assert ("push_sha", e.staging_sha, e.run_id) in rig.git.calls
    finish(rig)
    step(rig)
    e = entry(rig)
    assert (e.state, e.exit, e.flake, e.decided_at) == ("match", 0, False, "2026-12-20T12:00:00Z")
    assert rig.pro.started == [oracle_id(PARENT, 0)]


def test_infra_twice_then_green_uses_three_distinct_ids_and_nonces(tmp_path):
    rig = make(tmp_path)
    nonces = []
    for code in (124, 124, 0):
        step(rig)
        nonces.append(entry(rig).nonce)
        finish(rig, code)
    step(rig)
    e = entry(rig)
    assert e.state == "match" and e.tries == ["infra", "infra"]
    assert len(set(rig.pro.started)) == 3 and len(set(nonces)) == 3


def test_three_infra_tries_are_unresolved(tmp_path):
    rig = make(tmp_path)
    for _ in range(3):
        step(rig)
        finish(rig, 125)
    step(rig)
    e = entry(rig)
    assert e.state == "unresolved" and len(e.tries) == 3 and len(rig.pro.started) == 3


def test_two_timeouts_are_suite_timeout_with_no_third_start(tmp_path):
    rig = make(tmp_path)
    for _ in range(2):
        step(rig)
        finish(rig, 124, timed_out=True)
    step(rig)
    e = entry(rig)
    assert (e.state, e.note) == ("unresolved", "suite_timeout")
    assert e.tries == ["timed_out", "timed_out"] and len(rig.pro.started) == 2


def test_lost_while_running_charges_a_try_and_cancels(tmp_path):
    rig = make(tmp_path)
    step(rig)
    e = entry(rig)
    rig.pro.set_status(e.run_id, {"kind": "ok", "suite": {
        "nonce": e.nonce, "sha": e.staging_sha, "state": "lost"}})
    step(rig)
    assert entry(rig).tries == ["lost"]
    assert ("cancel", (e.run_id,)) in rig.pro.inner.calls


def test_decided_entry_is_cleaned_for_every_run_id(tmp_path):
    rig = make(tmp_path)
    for code in (124, 0):
        step(rig)
        finish(rig, code)
    ids = [oracle_id(PARENT, 0), oracle_id(PARENT, 1)]
    sha = entry(rig).staging_sha
    rig.reaper.tips = {f"queue/batch-{ids[0]}": sha, f"queue/batch-{ids[1]}": "f" * 40}
    step(rig)
    assert rig.reaper.deleted == [f"queue/batch-{ids[0]}"]
    assert ("unpin", PARENT) in rig.git.calls and entry(rig).cleaned is True
    step(rig)
    assert rig.reaper.deleted == [f"queue/batch-{ids[0]}"]
    assert rig.git.calls.count(("unpin", PARENT)) == 1
