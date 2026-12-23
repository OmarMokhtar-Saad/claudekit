"""The window reaches the dry run, the config switch and the oracle's cap function (X1-X3)."""
from __future__ import annotations

from claudekit.queue import batch_window
from tests.queue_flow.helpers.follow_rig import FollowRig


def test_x1_dry_run_shows_the_window_and_why(tmp_path):
    rig = FollowRig(tmp_path)
    rig.drive()
    plan = rig.disp.plan("demo")
    assert (plan["cap"], plan["cap_reason"]) == (2, "window")


def test_x2_switch_off_keeps_the_full_batch(tmp_path):
    rig = FollowRig(tmp_path, adaptive_window=0)
    rig.drive()
    assert [m["pr"] for m in rig.queue().batches[-1].members] == [1, 2, 4]
    assert rig.disp.plan("demo")["cap_reason"] == "config"


def test_x3_oracle_cap_function_follows_the_window(tmp_path):
    rig = FollowRig(tmp_path)
    rig.drive()
    assert batch_window.cap_fn(rig.disp.d.cfg, rig.store)("demo") == 2
