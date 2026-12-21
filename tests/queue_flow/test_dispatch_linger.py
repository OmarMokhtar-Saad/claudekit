from __future__ import annotations

from tests.queue_flow.helpers.dispatch_fakes import Rig, facts
from tests.queue_flow.helpers.fakes import make_entry

A, B = "a" * 40, "b" * 40
YOUNG = "2026-12-20T11:59:00Z"  # 60 s before the fixed clock
OLD = "2026-12-20T11:48:00Z"  # 720 s before the fixed clock


def ready(pr, sha, at):
    return make_entry(pr=pr, head_sha=sha, state="ready", ready_at=at)


def rig_for(tmp_path, entries, **cfg):
    rig = Rig(tmp_path, entries, **cfg)
    rig.git.heads = {e.pr: e.head_sha for e in entries}
    return rig


def test_linger_off_builds_young_entry(tmp_path):
    rig = rig_for(tmp_path, [ready(1, A, YOUNG)])
    assert rig.tick().started


def test_young_entry_waits(tmp_path):
    rig = rig_for(tmp_path, [ready(1, A, YOUNG)], batch_linger_s=600)
    assert not rig.tick().started
    assert rig.queue().batches == [] and rig.queue().entries[0].state == "ready"


def test_old_entry_builds(tmp_path):
    rig = rig_for(tmp_path, [ready(1, A, OLD)], batch_linger_s=600)
    assert rig.tick().started


def test_entry_builds_once_it_ages_out(tmp_path):
    rig = rig_for(tmp_path, [ready(1, A, YOUNG)], batch_linger_s=600)
    assert not rig.tick().started
    assert rig.tick(541).started  # 60 + 541 >= 600


def test_cap_reached_builds(tmp_path):
    rig = rig_for(tmp_path, [ready(1, A, YOUNG), ready(2, B, YOUNG)],
                  batch_linger_s=600, batch_cap=2)
    assert rig.tick().started


def test_hotfix_builds(tmp_path):
    rig = rig_for(tmp_path, [ready(1, A, YOUNG)], batch_linger_s=600)
    rig.forge.by_pr[1] = facts(head_sha=A, labels=("hotfix",))
    rig.forge.actors["hotfix"] = "owner"
    assert rig.tick().started


def test_old_entry_takes_young_one_along(tmp_path):
    rig = rig_for(tmp_path, [ready(1, A, OLD), ready(2, B, YOUNG)], batch_linger_s=600)
    report = rig.tick()
    members = [m["pr"] for m in rig.queue().batches[0].members]
    assert report.started and members == [1, 2]


def test_unparsable_ready_at_builds(tmp_path):
    rig = rig_for(tmp_path, [ready(1, A, "garbage")], batch_linger_s=600)
    assert rig.tick().started
