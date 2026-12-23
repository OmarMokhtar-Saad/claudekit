"""Runner faults inside a bisect trip the breaker (charge nothing) when a canary is configured."""
from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

import pytest

from claudekit.queue import outage
from claudekit.queue.bisect import Bisector
from claudekit.queue.dispatch import TickReport
from claudekit.queue.dispatch_follow import follow_up
from claudekit.queue.dispatch_reconcile import Waits
from tests.queue_flow.helpers.bisect_rig import REPO, head, red_rig
from tests.queue_flow.helpers.follow_rig import FollowRig

PRS = (1, 2, 3, 4)


def _lost(rig):
    rig.pro.reply_state = "lost"


def _silent(rig):
    rig.pro.stale_nonce = True
    rig.clock.moment += timedelta(seconds=rig.heartbeat_s + 1)


def _refused(rig):
    rig.pro.failing = lambda *args: {"ok": False, "kind": "error"}  # the next start


def _infra(rig):
    real = rig.pro.status

    def status(batch_id, nonce=None):
        reply = real(batch_id, nonce)
        reply["failing"]["result"]["infra_fault"] = True
        return reply

    rig.pro.status = status


FAULTS = {"run lost": _lost, "no fresh reply from the runner": _silent,
          "failing refused": _refused, "runner infrastructure fault": _infra}


def _bisector(rig, breaker):
    return Bisector(rig.store, rig.pro, rig.git, rig.sidecar, rig.clock,
                    Waits(rig.heartbeat_s, rig.heartbeat_s, breaker))


def _abort(tmp_path, why, breaker):
    rig = red_rig(tmp_path)
    bisector = _bisector(rig, breaker)
    bisector.step(REPO)  # starts rerun 1
    FAULTS[why](rig)
    assert rig.run(bisector).kind == "aborted"
    assert why in rig.entry(1).events[-1].note
    return rig


@pytest.mark.parametrize("why", FAULTS)
def test_fault_trips_without_charge_then_canary_charges_once(tmp_path, why):
    rig = _abort(tmp_path, why, True)
    assert [rig.entry(pr).attempts for pr in PRS] == [0, 0, 0, 0]
    record = outage.load(rig.queue())
    assert record["state"] == "suspect" and record["reason"] == why
    assert record["suspects"] == [{"pr": p, "head_sha": head(p), "via": "bisect"} for p in PRS]
    with rig.store.transaction(REPO) as queue:
        assert outage.canary_passed(queue, rig.clock.moment) == list(PRS)
    assert [rig.entry(pr).attempts for pr in PRS] == [1, 1, 1, 1]
    assert rig.queue().outage is None


@pytest.mark.parametrize("why", FAULTS)
def test_breaker_off_charges_at_abort(tmp_path, why):
    rig = _abort(tmp_path, why, False)
    assert [rig.entry(pr).attempts for pr in PRS] == [1, 1, 1, 1]
    assert rig.queue().outage is None


def test_merge_conflict_charges_and_never_trips(tmp_path):
    rig = red_rig(tmp_path)
    rig.git.conflict_shas = {head(1)}
    assert rig.run(_bisector(rig, True)).kind == "aborted"
    assert rig.entry(1).attempts == 1 and rig.queue().outage is None


def test_unreachable_and_suspended_never_trip(tmp_path):
    rig = red_rig(tmp_path)
    bisector = _bisector(rig, True)
    bisector.step(REPO)
    rig.pro.suspended = True
    assert bisector.step(REPO).kind == "wait" and rig.queue().outage is None
    rig.pro.unreachable = True
    bisector.step(REPO)
    rig.clock.moment += timedelta(seconds=rig.heartbeat_s + 1)
    assert bisector.step(REPO).kind == "aborted"
    assert rig.entry(1).attempts == 0 and rig.queue().outage is None


@pytest.mark.parametrize("canary", [("tests/a.py::t1",), ()])
def test_follow_up_passes_the_breaker_and_holds_the_oracle(tmp_path, canary):
    rig = FollowRig(tmp_path)
    cfg = SimpleNamespace(slug="o/demo", clone=tmp_path, canary_tests=canary)
    starts = []
    rig.disp.d.oracle = SimpleNamespace(step=lambda repo, c, report, allow: starts.append(allow))
    follow_up(rig.disp.d, "demo", cfg, TickReport("demo"))  # starts rerun 1
    rig.fpro.reply_state = "lost"
    follow_up(rig.disp.d, "demo", cfg, TickReport("demo"))
    assert rig.batch().state == "cancelled"
    assert (rig.queue().outage is not None) == bool(canary)
    assert starts == [True, not canary]
