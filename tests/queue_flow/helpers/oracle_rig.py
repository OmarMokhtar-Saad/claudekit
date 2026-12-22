"""Rig for the oracle tests: ``make_oracle`` wires the real oracle over fakes; CLI helpers."""
from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys
from argparse import Namespace
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, List, Sequence

from claudekit.queue.oracle_deps import OracleDeps
from claudekit.queue.oracle_store import Journal, OracleStore
from claudekit.queue.oracle_types import OracleEntry
from claudekit.queue.schema_types import Batch
from tests.queue_flow.helpers.fakes import NOW, FixedClock, make_entry, seed_queue
from tests.queue_flow.helpers.oracle_fakes import (
    FakeCi,
    FakeOracleGit,
    FakeReaperGit,
    StrictProPort,
)

REPO = "demo"
PARENT = "b-20261220-aaaaaa"


@dataclass
class OracleRig:
    oracle: Any
    store: Any  # the queue Store
    journal: OracleStore
    clock: FixedClock
    pro: StrictProPort
    git: FakeOracleGit
    ci: FakeCi
    reaper: FakeReaperGit
    state_dir: Path

    def advance(self, seconds: int) -> None:
        self.clock.moment += timedelta(seconds=seconds)


def would_land_queue(parents: Sequence[str] = ("b-20261220-aaaaaa",), prs_per: int = 1) -> List[Any]:
    """Batches in ``would_land`` plus their merged-pending entries; returns ``[batches, entries]``."""
    batches, entries = [], []
    for n, pid in enumerate(parents):
        members = []
        for k in range(prs_per):
            pr = 100 * (n + 1) + k
            sha = f"{pr:040x}"
            entries.append(make_entry(pr=pr, head_sha=sha, state="merged", batch_id=pid))
            members.append({"pr": pr, "head_sha": sha})
        batches.append(Batch(id=pid, base_sha="b" * 40, staging_sha=f"{n + 1:040x}"[::-1],
                             members=members, state="would_land", nonce="n" * 32,
                             started_at="2026-12-20T11:00:00Z", worktree="",
                             finished_at="2026-12-20T11:50:00Z"))
    return [batches, entries]


def make_oracle(tmp_path: Path, **kw: Any) -> OracleRig:
    """Build the oracle (lazy import: the class lands in a later plan step) over fakes."""
    oracle_cls = importlib.import_module("claudekit.queue.oracle").Oracle
    clock = FixedClock(NOW)
    state_dir = tmp_path / "state"
    batches, entries = kw.pop("queue", would_land_queue([]))
    store = seed_queue(state_dir, REPO, entries, clock)
    if batches:
        with store.transaction(REPO) as queue:
            queue.batches.extend(batches)
    journal = OracleStore(state_dir / "oracle")
    pro, git, ci, reaper = StrictProPort(), FakeOracleGit(), FakeCi(), FakeReaperGit()
    deps = OracleDeps(store, journal, pro, lambda repo: git, lambda repo: reaper, ci, clock,
                      kw.pop("heartbeat_s", 600), lambda repo: kw.pop("cap", 3),
                      unreachable_cap_s=kw.pop("unreachable_cap_s", None))
    return OracleRig(oracle_cls(deps), store, journal, clock, pro, git, ci, reaper, state_dir)


def assert_no_force(argvs: Sequence[Sequence[str]]) -> None:
    """No argv carries a force flag or a ``+`` refspec."""
    for argv in argvs:
        for arg in argv:
            assert arg not in ("--force", "-f", "--force-with-lease"), argv
            assert not arg.startswith("+"), argv


def make(tmp_path: Path, parents: Sequence[str] = (PARENT,), prs_per: int = 1, **kw: Any) -> OracleRig:
    """An oracle over ``would_land`` batches, its journal opened one day before ``NOW``."""
    rig = make_oracle(tmp_path, queue=would_land_queue(list(parents), prs_per), **kw)
    rig.journal.ensure(REPO, NOW - timedelta(days=1))
    return rig


def step(rig: OracleRig, allow_start: bool = True, cfg: Any = None) -> Any:
    """One oracle tick; returns the report (its ``notes`` hold failures)."""
    report = SimpleNamespace(notes=[])
    rig.oracle.step(REPO, cfg, report, allow_start)
    return report


def entry(rig: OracleRig, index: int = 0) -> Any:
    return rig.journal.load(REPO).entries[index]


SRC = str(Path(__file__).resolve().parents[3] / "src")
SINCE = "2020-01-01T00:00:00Z"


class FakeIo:
    def __init__(self, tty_in: bool = True, tty_out: bool = True) -> None:
        self.tty_in, self.tty_out = tty_in, tty_out

    def isatty_in(self) -> bool:
        return self.tty_in

    def isatty_out(self) -> bool:
        return self.tty_out


def ent(n: int, state: str = "match", **kw: Any) -> OracleEntry:
    return OracleEntry(parent_id=f"b-20200102-{n:06x}", staging_sha="a" * 40, base_sha="b" * 40,
                       members=[], seed="s" * 32, would_land_at="2020-01-02T00:00:00Z",
                       state=state, ci_verdict=kw.pop("ci_verdict", "ok"), **kw)


def finish(rig, exit_code=0, **flags):
    e = entry(rig)
    rig.pro.finish(e.run_id, e.nonce, e.staging_sha, exit_code, **flags)


def add_ready(rig):
    with rig.store.transaction("demo") as queue:
        queue.entries.append(make_entry(pr=900, head_sha="9" * 40, state="ready"))


def running_status(rig, state="running"):
    e = entry(rig)
    rig.pro.set_status(e.run_id, {"kind": "ok", "suite": {
        "nonce": e.nonce, "sha": e.staging_sha, "state": state}})


def suspend(rig):
    """Start (if pending), finish as suspended, judge without restarting."""
    step(rig)
    finish(rig, 1, suspended=True)
    return step(rig, allow_start=False)


def lose(rig):
    """Start (if pending), report a charged loss, judge without restarting."""
    step(rig)
    running_status(rig, "lost")
    step(rig, allow_start=False)


def write_journal(state_dir: Path, entries: list, repo: str = "r") -> Path:
    store = OracleStore(state_dir / "oracle")
    store.save(Journal(repo, SINCE, entries=entries))
    return state_dir / "oracle" / f"{repo}.json"


def write_config(tmp_path: Path, role: str = "air") -> Path:
    path = tmp_path / "queue.json"
    path.write_text(json.dumps({"role": role, "state_dir": str(tmp_path / "state"),
                                "mirror_dir": str(tmp_path / "mirror"),
                                "inbox_dir": str(tmp_path / "inbox")}))
    return path


def args(action: str, **kw: Any) -> Namespace:
    base = dict(action=action, parent=None, json=False, yes=False, wait=1.0, runner_config=None,
                root=None, config=None, repo="r")
    return Namespace(**{**base, **kw})


def ck(tmp_path: Path, *argv: str) -> "subprocess.CompletedProcess[str]":
    env = dict(os.environ, HOME=str(tmp_path / "home"), PYTHONPATH=SRC)
    return subprocess.run([sys.executable, "-m", "claudekit.cli.main", "queue", "oracle", *argv],
                          capture_output=True, text=True, env=env, timeout=60, stdin=subprocess.DEVNULL)
