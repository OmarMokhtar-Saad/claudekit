from __future__ import annotations

from claudekit.queue.bisect_state import probe_id
from tests.queue_flow.helpers.bisect_rig import BID, STAGING
from tests.queue_flow.helpers.follow_rig import FollowRig

TIP = "e" * 40
PROBES = [f"queue/batch-{probe_id(BID, k, 1)}" for k in (1, 2, 3)]


def test_red_batch_bisects_to_culprit_and_rebatches(tmp_path):
    rig = FollowRig(tmp_path)
    report = rig.drive()
    assert "bisect_culprit:3" in report.notes
    queue = rig.queue()
    assert rig.batch().state == "red" and rig.batch().finished_at
    by_pr = {e.pr: e for e in queue.entries}
    assert (by_pr[3].state, by_pr[3].failure_reason, by_pr[3].attempts) == (
        "failed", "bisect_culprit", 1)
    assert [m["pr"] for m in queue.batches[-1].members] == [1, 2]
    assert queue.batches[-1].id != BID
    assert all(by_pr[pr].batch_id == queue.batches[-1].id for pr in (1, 2))
    assert all(by_pr[pr].attempts == 0 for pr in (1, 2, 4))
    assert by_pr[4].batch_id is None and by_pr[4].state == "ready"
    assert len(rig.fpro.probe_calls) == 3  # probes 1, 2, 3 of 4


def test_no_new_batch_while_bisecting(tmp_path):
    rig = FollowRig(tmp_path)
    rig.fpro.busy = True  # the runner never accepts a run: the bisect stays pending
    for _ in range(3):
        rig.tick(1)
    assert [b.id for b in rig.queue().batches] == [BID]
    assert rig.batch().state == "bisecting"
    assert rig.pro.calls == [] and "push_batch" not in rig.fgit.names()


def test_plan_reports_blocked_while_bisecting(tmp_path):
    rig = FollowRig(tmp_path)
    plan = rig.disp.plan("demo")
    assert plan["blocked"] == "bisecting" and plan["batch"] is None
    rig.drive()
    assert rig.disp.plan("demo")["blocked"] is None


def test_single_member_red_fails_without_a_failing_call(tmp_path):
    rig = FollowRig(tmp_path, members=(1,))
    report = rig.drive()
    assert rig.fpro.calls == [] and "bisect_culprit:1" in report.notes
    assert rig.queue().entries[0].state == "failed"


def test_reaped_only_after_grace_and_foreign_branch_survives(tmp_path):
    rig = FollowRig(tmp_path)
    rig.drive()
    git = rig.reaper
    git.add_batch(BID, STAGING)
    for branch in PROBES + ["feature/x"]:
        git.local[branch] = git.remote[branch] = TIP
    rig.tick(10)
    assert git.calls == []  # finished_at is younger than grace_s
    rig.later(3600)
    report = rig.tick()
    assert ("remote", f"queue/batch-{BID}") in git.calls
    assert any(n.startswith("reaped:") for n in report.notes)
    assert "feature/x" in git.local and "feature/x" in git.remote


def test_probe_branches_of_a_finished_bisect_are_reaped_by_local_tip(tmp_path):
    """The sidecar is gone after the culprit: probe targets have no sha and take the local tip."""
    rig = FollowRig(tmp_path)
    rig.drive()
    assert not (rig.cfg.state_dir / "bisect" / f"{BID}.json").exists()
    git = rig.reaper
    for branch in PROBES:
        git.local[branch] = git.remote[branch] = TIP
    rig.later(3600)
    rig.tick()
    for branch in PROBES:
        assert ("remote", branch) in git.calls and branch not in git.local
        assert branch not in git.remote


def test_probe_branch_with_a_moved_remote_tip_is_kept(tmp_path):
    rig = FollowRig(tmp_path)
    rig.drive()
    git = rig.reaper
    git.local[PROBES[0]], git.remote[PROBES[0]] = TIP, "f" * 40
    rig.later(3600)
    rig.tick()
    assert PROBES[0] in git.remote and ("remote", PROBES[0]) not in git.calls


def test_follow_up_never_raises(tmp_path):
    rig = FollowRig(tmp_path)

    def boom(repo):
        raise RuntimeError("no git")

    rig.disp.d.reaper_for = boom
    rig.drive()
    rig.later(3600)
    assert "reap_failed:RuntimeError" in rig.tick().notes
