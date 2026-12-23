"""Production wiring: the real runner job writes accounting, and ``_tick`` wraps per repo."""
from __future__ import annotations

import dataclasses
import fcntl
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from claudekit.cli.queue import dispatch as cli
from claudekit.queue.runner_work import Worker
from queue_flow.helpers.runner_fakes import BATCH, NONCE, START_PID, make_runner


class _Proc:
    def __init__(self, popen):
        self.popen = popen
        self.pid = popen.pid if popen else 1

    def poll(self):
        return self.popen.poll() if self.popen else 0


def _spawn(argv, cwd, env, log_path):
    if argv[0] == "caffeinate":
        return _Proc(None)
    with open(log_path or os.devnull, "ab") as log:
        return _Proc(subprocess.Popen(list(argv), cwd=cwd, env=env, stdout=log, stderr=log))


@pytest.mark.parametrize("workers", [0, 2])
@pytest.mark.parametrize("checks", [False, True])
def test_runner_job_accounts_for_its_failure(tmp_path, workers, checks):
    extra = {"checks_script": "scripts/checks.py"} if checks else {}
    rig = make_runner(tmp_path, python=sys.executable, suite_workers=workers, **extra)
    job = rig.write_job()
    assert rig.lock.acquire(BATCH, NONCE, "start", START_PID, 120).status == "acquired"
    tree = rig.cfg.worktree(BATCH)
    (tree / "tests").mkdir(parents=True)
    (tree / "scripts").mkdir()
    (tree / "scripts" / "checks.py").write_text("")
    (tree / "tests" / "test_x.py").write_text("def test_bad():\n    assert 0\n\n"
                                               "def test_ok():\n    pass\n")
    deps = dataclasses.replace(rig.work_deps(), spawn=_spawn, environ=dict(os.environ),
                               sleep=lambda s: __import__("time").sleep(0.05))
    Worker(deps).run(job)
    body = json.loads((rig.run_dir() / "result.json").read_text())
    assert body["exit"] == 1 and body["failed_tests"] == ["tests/test_x.py::test_bad"]
    assert body["failures_accounted"] is True


def _entry(name):
    today = datetime.now(timezone.utc).date().isoformat()
    return {"test": f"tests/t.py::{name}", "reason": "slow", "added": today, "expires": today}


class _Ticks:
    """``cli._tick`` with a recording Dispatcher and oracle; no network."""

    def __init__(self, tmp_path, monkeypatch):
        self.state = tmp_path / "state"
        self.listed, self.built, self.oracles = tmp_path / "list", [], []
        repos = {name: {"slug": f"o/{name}", "clone": str(tmp_path / name)} for name in "ab"}
        cfg = SimpleNamespace(pro_host="h", pro_key="k", pro_user=None, bot_token_path=None,
                              state_dir=self.state, repos=repos)
        monkeypatch.setattr(cli.dc, "load", lambda path: cfg)
        monkeypatch.setattr(cli.queue_config, "load",
                            lambda path: SimpleNamespace(inbox_dir=tmp_path / "inbox"))
        monkeypatch.setattr("claudekit.queue.pro_client.ProClient", lambda *a: object())
        monkeypatch.setattr("claudekit.queue.forge_gh.GhForge", lambda *a: object())
        monkeypatch.setattr(cli, "_lander", lambda *a: None)
        monkeypatch.setattr(cli, "_oracle", lambda c, s, pro, e: self.oracles.append(pro) or pro)
        monkeypatch.setattr(cli, "_deps", lambda *a: a)
        monkeypatch.setattr(cli, "Dispatcher", lambda deps: SimpleNamespace(
            tick=lambda repo: self._ticked(deps)))

    def _ticked(self, deps):
        with open(self.state / ".dispatch.lock") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)  # released before the tick
        self.built.append(deps[5])
        return SimpleNamespace(status="ok", outcome="idle", promoted=[])

    def write(self, **repos):
        self.listed.write_text(json.dumps({"version": 1, "repos": repos}))
        self.listed.chmod(0o600)

    def run(self):
        self.built.clear()
        self.oracles.clear()
        assert cli._tick(SimpleNamespace(config=None, repo=None), self.listed) == 0

    def changes(self):
        return (self.state / "quarantine.log").read_text().count('"list_changed"')


def test_each_repo_gets_its_own_wrapper(tmp_path, monkeypatch, capsys):
    ticks = _Ticks(tmp_path, monkeypatch)
    ticks.write(a=[_entry("one")], b=[_entry("two")])
    ticks.run()
    assert [(p.repo, p.active) for p in ticks.built] == [
        ("a", {"tests/t.py::one"}), ("b", {"tests/t.py::two"})]
    assert ticks.oracles == ticks.built
    assert "quarantine: a list changed (1 entries)" in capsys.readouterr().out
    ticks.run()
    assert ticks.changes() == 2 and "list changed" not in capsys.readouterr().out
    ticks.write(a=[], b=[_entry("two")])
    ticks.run()
    assert ticks.changes() == 3


def test_unwritable_journal_waives_nothing(tmp_path, monkeypatch, capsys):
    ticks = _Ticks(tmp_path, monkeypatch)
    (ticks.state / "quarantine.log").mkdir(parents=True)
    ticks.write(a=[_entry("one")])
    ticks.run()
    assert [p.active for p in ticks.built] == [frozenset(), frozenset()]
    assert "quarantine: a journal write failed, list ignored this tick" in capsys.readouterr().out
