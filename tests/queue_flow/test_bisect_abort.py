"""Bisector robustness: waiting, resume, restart, crash, silence and abort outcomes."""
from __future__ import annotations

from datetime import timedelta

import pytest

from claudekit.queue import batch
from tests.queue_flow.helpers.bisect_rig import BID, REPO, Crash, Rig, bad_pr, head


def red_rig(tmp_path, pr=3, **kw):
    rig = Rig(tmp_path, **kw)
    rig.pro.exit_for = bad_pr(pr, rig.git)
    return rig


def test_busy_waits_without_advancing(tmp_path):
    rig = red_rig(tmp_path)
    rig.pro.busy = True
    assert rig.bisector.step(REPO).kind == "wait"
    saved = rig.sidecar.load(BID)
    assert saved is None or (not saved.started and saved.step == 1)
    assert rig.queue().batches[0].state == "bisecting"


def test_stale_nonce_reply_is_ignored(tmp_path):
    rig = red_rig(tmp_path)
    rig.bisector.step(REPO)  # starts rerun 1
    rig.pro.stale_nonce = True
    assert rig.bisector.step(REPO).kind == "wait"
    saved = rig.sidecar.load(BID)
    assert saved.phase == "rerun" and saved.reruns == []


def test_fresh_bisector_resumes_and_resends_identical_args(tmp_path):
    rig = red_rig(tmp_path)
    rig.pro.crash_after_call = True
    with pytest.raises(Crash):
        rig.bisector.step(REPO)
    first = rig.pro.calls[0]
    assert rig.run(rig.make()).kind == "culprit"
    assert rig.pro.calls[1] == first


def test_sidecar_loss_restarts_at_rerun_one_with_same_nonces(tmp_path):
    rig = red_rig(tmp_path)
    rig.bisector.step(REPO)
    first = rig.pro.calls[0]
    rig.sidecar.delete(BID)
    rig.bisector.step(REPO)
    assert rig.pro.calls[1] == first


def test_crash_after_open_tree_resumes_with_new_probe_id(tmp_path):
    rig = red_rig(tmp_path)
    rig.bisector.step(REPO)  # start rerun 1
    rig.bisector.step(REPO)  # rerun 1 red -> prefix phase
    rig.git.crash_in_merge = True
    with pytest.raises(Crash):
        rig.bisector.step(REPO)
    first_tree = [c for c in rig.git.calls if c[0] == "open_tree"][0][1]
    saved = rig.sidecar.load(BID)
    assert saved.probe_sha is None and saved.build_try == 1
    assert rig.run(rig.make()).kind == "culprit"
    trees = [c[1] for c in rig.git.calls if c[0] == "open_tree"]
    assert trees[1] != first_tree and len(set(trees)) == len(trees)
    names = {b for b, _ in rig.bisector.probe_branches(rig.queue().batches[0])}
    assert "queue/batch-" + first_tree in names


def test_silence_beyond_heartbeat_aborts(tmp_path):
    rig = red_rig(tmp_path, heartbeat_s=100)
    rig.bisector.step(REPO)
    rig.pro.stale_nonce = True
    assert rig.bisector.step(REPO).kind == "wait"
    rig.clock.moment += timedelta(seconds=101)
    assert rig.bisector.step(REPO).kind == "aborted"
    parent = rig.queue().batches[0]
    assert parent.state == "cancelled" and parent.finished_at
    for pr in (1, 2, 3, 4):
        assert rig.entry(pr).attempts == 1 and rig.entry(pr).state == "ready"


def test_unreachable_failing_call_aborts(tmp_path):
    rig = red_rig(tmp_path)
    rig.pro.unreachable = True
    assert rig.bisector.step(REPO).kind == "aborted"


def test_lost_run_aborts(tmp_path):
    rig = red_rig(tmp_path)
    rig.bisector.step(REPO)
    rig.pro.reply_state = "lost"
    assert rig.bisector.step(REPO).kind == "aborted"


def test_probe_merge_conflict_aborts_and_closes_tree(tmp_path):
    rig = red_rig(tmp_path)
    rig.git.conflict_shas = {head(1)}
    assert rig.run().kind == "aborted"
    assert rig.git.names().count("open_tree") == rig.git.names().count("close_tree") == 1
    assert "push_batch" not in rig.git.names()
    assert rig.queue().batches[0].state == "cancelled"
    assert rig.entry(1).events[-1].note.startswith("bisect aborted")


def test_empty_failed_tests_aborts(tmp_path):
    rig = red_rig(tmp_path, tests=())
    assert rig.bisector.step(REPO).kind == "aborted" and not rig.pro.calls
    assert "no failed tests" in rig.entry(1).events[-1].note


def test_abort_at_cap_flags_needs_owner(tmp_path):
    rig = red_rig(tmp_path, attempts=(2, 0, 0, 0))
    rig.pro.unreachable = True
    rig.bisector.step(REPO)
    assert batch.NEEDS_OWNER in rig.entry(1).labels
    assert batch.NEEDS_OWNER not in rig.entry(2).labels
