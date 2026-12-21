"""Dispatcher wiring of the lander: off = no push, on = lands, a raising lander or alerts = notes."""
from __future__ import annotations

from typing import Any

from claudekit.queue import alerts
from claudekit.queue.dispatch import Deps, Dispatcher
from claudekit.queue.dispatch_config import RepoCfg
from claudekit.queue.inbox import Inbox
from tests.queue_flow.helpers.dispatch_fakes import FakeProPort, FakeStagingGit, make_cfg
from tests.queue_flow.helpers.land_fakes import REPO, LandRig, land_rig


def _disp(tmp_path, rig: LandRig, land: int, lander: Any) -> Dispatcher:
    cfg = make_cfg(tmp_path, repos={REPO: RepoCfg(f"o/{REPO}", tmp_path / "clone")}, land=land)
    clock = rig.lander.d.clock
    inbox = Inbox(tmp_path / "inbox", clock, lambda: "u" * 32)
    deps = Deps(cfg, rig.store, inbox, rig.forge, lambda repo: FakeStagingGit(), FakeProPort(),
                clock, lambda: "u" * 32, lander=lander)
    return Dispatcher(deps)


def test_without_a_lander_nothing_is_pushed(tmp_path):
    rig = land_rig(tmp_path)
    report = _disp(tmp_path, rig, 0, None).tick(REPO)
    assert report.status == "ok" and rig.git.pushes == []
    assert rig.batch().state == "would_land"
    assert not any(n.startswith("land") for n in report.notes)


def test_with_a_lander_the_batch_lands(tmp_path):
    rig = land_rig(tmp_path)
    report = _disp(tmp_path, rig, 1, rig.lander).tick(REPO)
    assert report.status == "ok" and len(rig.git.pushes) == 1
    assert rig.batch().state == "landed" and any(n.startswith("landed:") for n in report.notes)


def test_a_raising_lander_is_a_note_and_the_tick_goes_on(tmp_path):
    rig = land_rig(tmp_path)
    boards = []

    class Boom:
        def step(self, repo: str, repo_cfg: Any, report: Any) -> None:
            raise RuntimeError("x")

    disp = _disp(tmp_path, rig, 1, Boom())
    disp.d.render_board = lambda: boards.append(1)
    report = disp.tick(REPO)
    assert report.status == "ok" and "land_failed:RuntimeError" in report.notes
    assert boards == [1] and rig.git.pushes == []


def test_alerts_raising_keeps_status_ok(tmp_path, monkeypatch):
    rig = land_rig(tmp_path)

    def boom(*a: Any, **k: Any) -> int:
        raise RuntimeError("x")

    monkeypatch.setattr(alerts, "apply", boom)
    report = _disp(tmp_path, rig, 0, None).tick(REPO)
    assert report.status == "ok" and "alerts_failed:RuntimeError" in report.notes


def test_land_off_marks_the_batch_ready_for_merge(tmp_path):
    rig = land_rig(tmp_path)
    _disp(tmp_path, rig, 0, None).tick(REPO)
    notes = [e.events[-1].note for e in rig.queue().entries]
    assert notes and all(n == alerts.READY_NOTE for n in notes)
