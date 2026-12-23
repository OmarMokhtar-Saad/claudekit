"""Breaker wiring in the dispatcher: faults trip, nothing new starts, green batches still land."""
from __future__ import annotations

from datetime import timedelta

import pytest

from claudekit.queue.dispatch import Deps, Dispatcher
from claudekit.queue.dispatch_config import RepoCfg
from claudekit.queue.inbox import Inbox
from tests.queue_flow.helpers import canary_rig as cr
from tests.queue_flow.helpers.dispatch_fakes import FakeProPort, FakeStagingGit, make_cfg
from tests.queue_flow.helpers.fakes import NOW
from tests.queue_flow.helpers.land_fakes import REPO, land_rig
from tests.queue_flow.helpers.lease_rig import reply
from tests.queue_flow.helpers.outage_rig import CAP, offline, ready

FAULTS = {
    "heartbeat": lambda rig: rig.pro.replies.update(status={"ok": False, "kind": "error"}),
    "suite_lost": lambda rig: reply(rig, "lost"),
    "infra": lambda rig: reply(rig, "done", exit=1, infra_fault=True),
    "lease": lambda rig: reply(rig, "running", lock=NOW - timedelta(hours=1)),
}


def _started(tmp_path, tests=cr.CANARY):
    rig = cr.canary_rig(tmp_path, [ready(1), ready(2)], tests=tests)
    assert rig.tick().started
    return rig


def _lose(rig, fault):
    FAULTS[fault](rig)
    if fault == "lease":  # stale at two sightings
        rig.tick(1)
    return rig.tick(3000 if fault == "heartbeat" else 1)


@pytest.mark.parametrize("fault", sorted(FAULTS))
def test_a_fault_trips_uncharged_and_builds_nothing(tmp_path, fault):
    rig = _started(tmp_path)
    assert _lose(rig, fault).outcome == "lost"
    rig.tick(60)
    assert cr.starts(rig) == 1 and len(rig.queue().batches) == 1
    assert [(e.state, e.attempts) for e in rig.queue().entries] == [("ready", 0)] * 2
    record = cr.record(rig)
    assert [(s["pr"], s["via"]) for s in record["suspects"]] == [(1, "batch"), (2, "batch")]
    assert rig.disp.plan("demo")["blocked"] == "runner_outage"
    assert cr.pass_canary(rig) == [1, 2]
    assert [e.attempts for e in rig.queue().entries] == [1, 1]
    rig.pro.replies.pop("status")
    assert rig.tick(1).started and cr.starts(rig) == 2


@pytest.mark.parametrize("fault", sorted(FAULTS))
def test_breaker_off_charges_at_once_and_rebuilds(tmp_path, fault):
    rig = _started(tmp_path, tests=())
    _lose(rig, fault)
    assert cr.record(rig) is None and cr.starts(rig) == 2
    assert [e.attempts for e in rig.queue().entries] == [1, 1]


@pytest.mark.parametrize("case", ["suspended", "mismatch", "other_nonce", "unreachable"])
def test_these_losses_never_trip(tmp_path, case):
    rig = _started(tmp_path)
    if case == "suspended":
        reply(rig, "done", suspended=True, infra_fault=True)
    elif case == "mismatch":
        rig.pro.replies["status"] = {"ok": False, "kind": "mismatch"}
    elif case == "other_nonce":
        reply(rig, "running", nonce="f" * 32)
    else:
        offline(rig, "status")
    assert rig.tick(CAP + 60 if case == "unreachable" else 1).outcome == "lost"
    assert cr.record(rig) is None


def test_a_refused_start_trips_until_the_lost_cap(tmp_path):
    rig = cr.canary_rig(tmp_path)
    rig.pro.replies["start"] = {"ok": False, "kind": "error"}
    cr.answer_canary(rig, result={"exit": 0})
    rig.tick(1)  # refused: trips
    for attempt in (1, 2, 3):
        assert [s["pr"] for s in cr.record(rig)["suspects"]] == [1]
        assert cr.starts(rig) == attempt
        rig.tick(1)  # the canary is asked
        assert "canary_passed" in rig.tick(1).notes  # charged; the same tick rebuilds
        assert rig.queue().entries[0].attempts == attempt
    entry = rig.queue().entries[0]
    assert (entry.state, entry.failure_reason) == ("failed", "runner_lost")
    rig.tick(1)
    assert cr.starts(rig) == 3


@pytest.mark.parametrize("kind,tests", [("busy", cr.CANARY), ("error", ())])
def test_a_busy_start_or_breaker_off_does_not_trip(tmp_path, kind, tests):
    rig = cr.canary_rig(tmp_path, tests=tests)
    rig.pro.replies["start"] = {"ok": False, "kind": kind}
    rig.tick()
    assert cr.record(rig) is None and rig.queue().entries[0].attempts == 0


def test_an_outage_lands_the_green_batch_but_starts_no_oracle_run(tmp_path):
    rig = land_rig(tmp_path)
    cfg = make_cfg(tmp_path, repos={REPO: RepoCfg(f"o/{REPO}", tmp_path / "clone")}, land=1)
    clock = rig.lander.d.clock
    oracle = cr.FakeOracle()
    pro = FakeProPort()
    disp = Dispatcher(Deps(
        cfg, rig.store, Inbox(tmp_path / "inbox", clock, lambda: "u" * 32), rig.forge,
        lambda repo: FakeStagingGit(), pro, clock, lambda: "u" * 32,
        lander=rig.lander, oracle=oracle))
    cr.enable(disp, REPO)
    cr.trip(rig.store, clock, REPO)
    disp.tick(REPO)
    assert rig.batch().state == "landed" and len(rig.git.pushes) == 1
    assert oracle.allowed == [False]
    assert not [c for c in pro.calls if c[0] == "start"]
