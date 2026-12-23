"""Dry-run polling: lost replies, lost runs and the heartbeat clocks (V3, V4, V7)."""
from __future__ import annotations

from claudekit.queue import outage
from claudekit.queue.pro_client import ProUnreachable
from tests.queue_flow.helpers.dry_fakes import DryRig

MISMATCH = {"ok": True, "kind": "mismatch"}
ERROR = {"ok": False, "kind": "error"}


def _gone(*_args):
    raise ProUnreachable("ssh_failed")


def test_lost_start_reply_is_adopted(tmp_path):
    r = DryRig(tmp_path)
    r.rig.pro.replies["start"] = _gone
    r.start()
    assert r.run()["state"] == "building" and r.run()["started_at"]
    r.later(30)
    assert r.run()["state"] == "building" and r.verbs("cancel") == 0
    r.suite("running")
    r.step(allow_start=False)
    assert r.run()["state"] == "testing" and r.run()["fresh_at"]
    assert r.verbs("start") == 1


def test_three_losses_end_in_runner_lost_without_an_outage(tmp_path):
    r = DryRig(tmp_path)
    r.rig.pro.replies["status"] = MISMATCH
    r.rig.pro.replies["cancel"] = _gone  # best effort: the loss still counts
    r.request()
    for losses in (1, 2):
        r.step()
        r.step()
        assert r.run() is None and r.pending()[0]["losses"] == losses
        assert r.reaper.remote == {}
    before = r.queue_files()
    r.step()
    r.step()
    assert r.verbs("start") == 3 and r.verbs("cancel") == 3
    assert r.run() is None and r.pending() == []
    [body] = r.api.bodies()
    assert "error" in body and "runner_lost" in body
    assert r.queue_files() == before and not outage.is_open(r.rig.queue())


def _healthy(tmp_path):
    r = DryRig(tmp_path)
    r.start()
    r.suite("running")
    for _ in range(4):  # 1600 s in all, past heartbeat_s (600)
        r.later(400)
    assert r.run()["state"] == "testing" and r.verbs("cancel") == 0
    return r


def test_error_replies_reach_the_heartbeat_cap(tmp_path):
    r = _healthy(tmp_path)
    r.rig.pro.replies["status"] = ERROR
    r.later(400)
    assert r.run()["state"] == "testing" and r.verbs("cancel") == 0
    r.later(400)
    assert r.run() is None and r.verbs("cancel") == 1 and r.pending()[0]["losses"] == 1


def test_unreachable_reaches_the_long_cap(tmp_path):
    r = _healthy(tmp_path)
    r.rig.pro.replies["status"] = _gone
    step = r.rig.cfg.unreachable_cap_s // 2 - 10
    r.later(step)
    r.later(step)
    assert r.run()["state"] == "testing" and r.verbs("cancel") == 0
    r.later(step)
    assert r.run() is None and r.verbs("cancel") == 1
