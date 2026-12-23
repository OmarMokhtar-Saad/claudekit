"""Dry run inside the tick: build gate, oracle gate, failure note, inbox start (S6-S9, S11)."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import pytest

from claudekit.cli.queue import dispatch as cli
from claudekit.queue.dispatch_config import RepoCfg
from claudekit.queue.dry_run import DryRun
from claudekit.queue.quarantine_pro import QuarantinePro
from claudekit.queue.store import Store
from tests.queue_flow.helpers.dispatch_fakes import facts, make_cfg
from tests.queue_flow.helpers.dry_fakes import PINNED, DryRig
from tests.queue_flow.helpers.fakes import FixedClock, make_entry


class _Holder:
    def __init__(self, holds: bool = True, boom: bool = False) -> None:
        self.holds, self.boom, self.calls = holds, boom, []

    def holds_runner(self, repo: str) -> bool:
        return self.holds

    def step(self, repo: str, repo_cfg: Any, report: Any, allow_start: bool = True) -> None:
        self.calls.append((repo, allow_start))
        if self.boom:
            raise RuntimeError("boom")


def test_ready_pr_waits_for_the_running_dry_run(tmp_path):
    r = DryRig(tmp_path)
    r.rig.disp.d.dry_run = r.dry
    r.start()
    r.suite("running")
    entry = make_entry(pr=8, head_sha=PINNED, author="owner", state="ready",
                       ready_at="2026-12-20T10:00:00Z")
    with r.rig.store.transaction("demo") as queue:
        queue.entries.append(entry)
    r.rig.forge.by_pr[8] = facts()
    report = r.rig.tick()
    assert "dry_run_holds" in report.notes and r.rig.queue().batches == []
    assert len(r.starts()) == 1
    r.suite("done", exit=0)
    report = r.rig.tick()
    assert "dry_run_holds" not in report.notes and len(r.rig.queue().batches) == 1
    assert r.run() is None and len(r.starts()) == 2


@pytest.mark.parametrize("canary", [(), ("tests/t.py::a",)])
@pytest.mark.parametrize("holds", [True, False])
def test_oracle_may_not_start_while_a_dry_run_holds(tmp_path, canary, holds):
    r = DryRig(tmp_path)
    r.rig.cfg.repos["demo"] = replace(r.rig.cfg.repos["demo"], canary_tests=canary)
    oracle = _Holder(holds=False)
    r.rig.disp.d.oracle = oracle
    r.rig.disp.d.dry_run = _Holder(holds=holds)
    r.rig.tick()
    assert oracle.calls == [("demo", not holds)]


def test_a_failing_dry_step_is_only_a_note(tmp_path):
    r = DryRig(tmp_path)
    fake = _Holder(holds=False, boom=True)
    r.rig.disp.d.dry_run = fake
    report = r.rig.tick()
    assert fake.calls == [("demo", True)] and report.status == "ok"
    assert "dry_run_failed:RuntimeError" in report.notes and r.rig.sink == ["board"]


def test_a_tick_takes_the_inbox_request_and_starts_it(tmp_path):
    r = DryRig(tmp_path)
    r.rig.disp.d.dry_run = r.dry
    r.rig.inbox.drop("dry-run", {"repo": "demo", "pr": 7, "head_sha": PINNED})
    report = r.rig.tick()
    assert report.ingested == 1
    assert len(r.starts()) == 1 and r.run()["state"] == "testing"


@pytest.mark.parametrize("token", [False, True])
def test_cli_tick_wires_the_dry_run(tmp_path, monkeypatch, token):
    path = tmp_path / "token"
    path.write_text("t\n", encoding="utf-8")
    cfg = make_cfg(tmp_path, pro_host="h", pro_key=tmp_path / "key",
                   repos={"demo": RepoCfg("o/demo", tmp_path / "clone")},
                   bot_token_path=path if token else None)
    built: list = []
    oracle = object()
    monkeypatch.setattr(cli.dc, "load", lambda p: cfg)
    monkeypatch.setattr(cli.queue_config, "load",
                        lambda p: SimpleNamespace(inbox_dir=tmp_path / "inbox"))
    monkeypatch.setattr("claudekit.queue.pro_client.ProClient", lambda *a: object())
    monkeypatch.setattr("claudekit.queue.forge_gh.GhForge", lambda *a: object())
    monkeypatch.setattr(cli, "_lander", lambda *a: None)
    monkeypatch.setattr(cli, "_oracle", lambda *a: oracle)
    monkeypatch.setattr(cli, "Dispatcher", lambda deps: built.append(deps) or SimpleNamespace(
        tick=lambda repo: SimpleNamespace(status="ok", outcome="idle", promoted=[])))
    assert cli._tick(SimpleNamespace(config=None, repo=None), tmp_path / "list") == 0
    deps = built[0]
    assert "dry-run" in deps.handlers and isinstance(deps.dry_run, DryRun)
    wired = deps.dry_run.d
    assert wired.runs.root == cfg.state_dir / "dry-run"
    assert isinstance(wired.pro, QuarantinePro) and wired.pro is deps.pro
    assert wired.oracle is oracle is deps.oracle
    assert wired.api is (deps.github.api if token else None)


def test_the_plan_path_gets_no_dry_run(tmp_path):
    store = Store(tmp_path / "state", FixedClock())
    cfg = make_cfg(tmp_path)
    deps = cli._deps(cfg, tmp_path / "inbox", store, object(), {}, None, dry_run=True)
    assert deps.dry_run is None
