"""A batch member that reached a terminal state is never revived or re-batched."""
from __future__ import annotations

from tests.queue_flow.helpers.dispatch_fakes import FakeStagingGit, facts
from tests.queue_flow.helpers.land_fakes import REPO, bid, land_dispatcher, land_rig

A, B = 100, 101


def _entry(rig, pr):
    return next(e for e in rig.queue().entries if e.pr == pr)


def _merged_events(entry):
    return [ev for ev in entry.events if ev.state == "merged"]


def test_a_member_merged_on_the_forge_stays_merged_and_is_not_rebatched(tmp_path):
    rig = land_rig(tmp_path)
    rig.forge.by_pr[B] = facts(state="merged", head_sha=f"{B:040x}")
    git = FakeStagingGit(heads={A: f"{A:040x}"})
    disp = land_dispatcher(tmp_path, rig, 1, rig.lander, git=git)

    disp.tick(REPO)

    assert _entry(rig, B).state == "merged"
    assert len(_merged_events(_entry(rig, B))) == 1
    assert rig.batch().state == "cancelled"
    assert any(ev.state == "ready" for ev in _entry(rig, A).events)

    disp.tick(REPO)

    assert _entry(rig, B).state == "merged"
    assert len(_merged_events(_entry(rig, B))) == 1
    later = [b for b in rig.queue().batches if b.id != bid(1)]
    assert all(B not in [m["pr"] for m in b.members] for b in later)
