"""Dispatcher wiring of the G1 oracle: every follow_up path, the runner hold, failure notes."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any, List, Optional, Tuple

import pytest

from claudekit.queue.dispatch import TickReport
from claudekit.queue.dispatch_follow import follow_up
from claudekit.queue.oracle import Oracle
from claudekit.queue.oracle_deps import OracleDeps
from claudekit.queue.oracle_store import OracleStore
from tests.queue_flow.helpers.dispatch_fakes import Rig
from tests.queue_flow.helpers.fakes import make_entry


class StubOracle:
    def __init__(self, holds: bool = False, boom: bool = False) -> None:
        self.calls: List[Tuple[str, bool]] = []
        self.holds, self.boom = holds, boom

    def holds_runner(self, repo: str) -> bool:
        return self.holds

    def step(self, repo: str, repo_cfg: Any, report: Any, allow_start: bool = True) -> None:
        self.calls.append((repo, allow_start))
        if self.boom:
            raise RuntimeError("x")


def _rig(tmp_path, stub: Optional[StubOracle], ready: bool = False) -> Rig:
    entries = [make_entry(pr=1, state="ready", ready_at="2026-12-20T10:00:00Z")] if ready else []
    rig = Rig(tmp_path, entries)
    rig.disp.d.oracle = stub  # type: ignore[assignment]
    return rig


def _bisect_broken(rig: Rig) -> None:
    def boom(repo: str) -> Any:
        raise RuntimeError("git")

    rig.disp.d.git_for = boom  # type: ignore[assignment]


def _reaper_none(rig: Rig) -> None:
    rig.disp.d.reaper_for = None


def _normal(rig: Rig) -> None:
    rig.disp.d.reaper_for = lambda repo: SimpleNamespace()  # type: ignore[assignment,return-value]


@pytest.mark.parametrize("path,cfg_none,setup,expected", [
    ("repo_cfg None", True, _normal, []),
    ("bisect failure", False, _bisect_broken, [("demo", False)]),
    ("reaper None", False, _reaper_none, [("demo", True)]),
    ("normal", False, _normal, [("demo", True)]),
])
def test_oracle_step_runs_once_per_path(tmp_path, path, cfg_none, setup, expected):
    stub = StubOracle()
    rig = _rig(tmp_path, stub)
    setup(rig)
    cfg = None if cfg_none else rig.cfg.repos["demo"]
    follow_up(rig.disp.d, "demo", cfg, TickReport("demo"))
    assert stub.calls == expected, path


def test_oracle_runs_before_the_reaper(tmp_path):
    stub, order = StubOracle(), []
    rig = _rig(tmp_path, stub)

    def reaper(repo: str) -> Any:
        order.append(("reaper", list(stub.calls)))
        raise RuntimeError("stop")

    rig.disp.d.reaper_for = reaper  # type: ignore[assignment]
    report = rig.tick()
    assert order == [("reaper", [("demo", True)])]
    assert "reap_failed:RuntimeError" in report.notes


def test_oracle_exception_becomes_a_note_and_the_tick_completes(tmp_path):
    rig = _rig(tmp_path, StubOracle(boom=True))
    report = rig.tick()
    assert "oracle_failed:RuntimeError" in report.notes and report.status == "ok"


def test_runner_hold_skips_the_build(tmp_path):
    rig = _rig(tmp_path, StubOracle(holds=True), ready=True)
    rig.tick()
    assert "push_batch" not in rig.git.calls and rig.queue().batches == []


def test_runner_free_builds(tmp_path):
    rig = _rig(tmp_path, StubOracle(holds=False), ready=True)
    rig.tick()
    assert "push_batch" in rig.git.calls


def test_no_oracle_means_no_calls(tmp_path):
    rig = _rig(tmp_path, None)
    assert rig.tick().status == "ok"


def test_disabled_oracle_enrols_nothing(tmp_path):
    rig = _rig(tmp_path, None)
    deps = OracleDeps(rig.store, OracleStore(tmp_path / "state" / "oracle"), rig.pro,
                      lambda repo: rig.git, lambda repo: None, None, rig.clock, 600,
                      lambda repo: 3, enabled=False)
    rig.disp.d.oracle = Oracle(deps)  # type: ignore[assignment]
    report = rig.tick()
    assert not any(n.startswith("oracle") for n in report.notes)
    assert not (tmp_path / "state" / "oracle").exists()
