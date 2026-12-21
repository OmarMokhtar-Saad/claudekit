"""Every way the lander must refuse to push, one test per blueprint verify item."""
from __future__ import annotations

import pytest

from tests.queue_flow.helpers.dispatch_fakes import facts
from tests.queue_flow.helpers.land_fakes import bid, land_rig, staging


def _refused(rig, note=None, state="would_land"):
    report = rig.step()
    assert rig.git.pushes == []
    assert rig.batch().state == state
    if note:
        assert note in report.notes
    return report


def _rebuilt(rig, note):
    _refused(rig, note, "cancelled")
    assert rig.states() == ["ready", "ready"]


def test_trunk_moved_rebuilds(tmp_path):
    rig = land_rig(tmp_path)
    rig.git.trunk = "d" * 40
    _rebuilt(rig, "land_stale:trunk_moved")


def test_repo_not_allow_listed(tmp_path):
    rig = land_rig(tmp_path, slug="o/demo", repo="demo")
    rig.step()
    assert rig.git.pushes == [] and rig.batch().state == "would_land"


def test_fetched_branch_sha_differs(tmp_path):
    rig = land_rig(tmp_path)
    rig.git.branches[bid(1)] = "e" * 40
    _rebuilt(rig, "land_stale:sha_mismatch")


def test_branch_deleted_is_sha_missing(tmp_path):
    rig = land_rig(tmp_path)
    rig.git.branches[bid(1)] = None
    _rebuilt(rig, "land_stale:sha_missing")


def test_not_fast_forward(tmp_path):
    rig = land_rig(tmp_path)
    rig.git.ff = False
    _rebuilt(rig, "land_stale:not_ff")


def test_paused_leaves_batch_untouched(tmp_path):
    rig = land_rig(tmp_path)
    rig.edit(paused=True)
    _refused(rig, "land_paused")
    assert rig.states() == ["ready", "ready"]


def test_paused_between_recheck_and_push(tmp_path):
    rig = land_rig(tmp_path)
    original = rig.git.has_commit

    def pause_then_answer(sha):
        rig.edit(paused=True)
        return original(sha)

    rig.git.has_commit = pause_then_answer
    _refused(rig)


@pytest.mark.parametrize("kw", [
    {"state": "mismatch"}, {"state": "pending"}, {"state": "unresolved"},
    {"ci_verdict": "failed"}, {"ci_verdict": "pending"}])
def test_oracle_not_cleared(tmp_path, kw):
    rig = land_rig(tmp_path)
    rig.journal_set(**kw)
    _refused(rig)


@pytest.mark.parametrize("change,note", [
    ({"state": "closed"}, "member_not_open"),
    ({"head_sha": "f" * 40}, "head_changed"),
    ({"labels": ("hotfix",)}, "label_changed")])
def test_member_changed(tmp_path, change, note):
    rig = land_rig(tmp_path)
    rig.forge.by_pr[101] = facts(**{"head_sha": f"{101:040x}", **change})
    _rebuilt(rig, f"land_stale:{note}")


def test_token_failure(tmp_path):
    rig = land_rig(tmp_path)
    rig.tokens.fail = "http_failed"
    _refused(rig, "land_token:http_failed")


def test_push_nonzero_keeps_would_land(tmp_path):
    rig = land_rig(tmp_path)
    rig.git.push_code = 1
    report = rig.step()
    assert len(rig.git.pushes) == 1 and "land_push_failed" in report.notes
    assert rig.batch().state == "would_land"
    assert not (rig.audit / "land.log").exists()


def test_journal_sha_differs(tmp_path):
    rig = land_rig(tmp_path)
    rig.journal_set(staging_sha=staging(9))
    _rebuilt(rig, "land_stale:journal_mismatch")


def test_already_landed_recovers_without_push(tmp_path):
    rig = land_rig(tmp_path)
    rig.git.trunk = staging(1)
    report = rig.step()
    assert rig.git.pushes == []
    assert rig.batch().state == "landed" and rig.states() == ["merged", "merged"]
    assert f"land_recovered:{bid(1)}" in report.notes


def test_log_failure_keeps_batch_landed(tmp_path):
    rig = land_rig(tmp_path)
    rig.audit.write_text("not a directory")
    report = rig.step()
    assert len(rig.git.pushes) == 1 and rig.batch().state == "landed"
    assert "land_log_failed" in report.notes and f"landed:{bid(1)}" in report.notes
