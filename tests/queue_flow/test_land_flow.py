"""The lander's happy path: one push, batch landed, members merged, audit line without a token."""
from __future__ import annotations

import json

from tests.queue_flow.helpers.land_fakes import TOKEN, bid, land_rig, staging


def test_happy_path_lands_once(tmp_path):
    rig = land_rig(tmp_path)
    report = rig.step()
    assert rig.git.pushes == [(staging(1), TOKEN)]
    assert rig.batch().state == "landed"
    assert rig.states() == ["merged", "merged"]
    assert f"landed:{bid(1)}" in report.notes
    text = (rig.audit / "land.log").read_text()
    lines = text.splitlines()
    assert len(lines) == 1
    line = json.loads(lines[0])
    assert (line["repo"], line["batch"], line["sha"], line["prs"]) == (
        "claudekit", bid(1), staging(1), [100, 101])
    assert TOKEN not in text


def test_members_are_freed_from_batch(tmp_path):
    rig = land_rig(tmp_path)
    rig.step()
    assert all(e.batch_id is None and e.merged_at for e in rig.queue().entries)


def test_nothing_to_land_is_quiet(tmp_path):
    rig = land_rig(tmp_path, batches=0)
    report = rig.step()
    assert rig.git.pushes == [] and report.notes == []


def test_two_batches_land_one_per_tick_then_rebuild(tmp_path):
    rig = land_rig(tmp_path, batches=2)
    first = rig.step()
    assert len(rig.git.pushes) == 1 and rig.batch(1).state == "landed"
    assert rig.batch(2).state == "would_land"
    assert f"landed:{bid(1)}" in first.notes
    second = rig.step()
    assert len(rig.git.pushes) == 1  # trunk moved under batch 2: no second push
    assert "land_stale:trunk_moved" in second.notes
    assert rig.batch(2).state == "cancelled"
    assert rig.states(2) == ["ready", "ready"]


def test_forge_error_retries_next_tick(tmp_path):
    rig = land_rig(tmp_path)
    rig.forge.fail = True
    report = rig.step()
    assert rig.git.pushes == [] and rig.batch().state == "would_land"
    assert report.notes == ["land_error:ForgeError"]
    rig.forge.fail = False
    rig.step()
    assert rig.batch().state == "landed"
