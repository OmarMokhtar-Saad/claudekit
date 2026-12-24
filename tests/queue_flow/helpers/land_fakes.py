"""Fakes and the rig for the lander tests: scriptable git, tokens, a seeded queue and journal."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

from claudekit.queue.app_token import TokenError
from claudekit.queue.dispatch import Deps, Dispatcher
from claudekit.queue.dispatch_config import RepoCfg
from claudekit.queue.inbox import Inbox
from claudekit.queue.land import LandDeps, Lander
from claudekit.queue.oracle_store import Journal, OracleStore
from claudekit.queue.oracle_types import OracleEntry
from claudekit.queue.runner_git import ExecResult
from claudekit.queue.schema_types import Batch
from tests.queue_flow.helpers.dispatch_fakes import (
    FakeForge,
    FakeProPort,
    FakeStagingGit,
    facts,
    make_cfg,
)
from tests.queue_flow.helpers.fakes import NOW, FixedClock, make_entry, seed_queue

REPO = "claudekit"
BASE = "b" * 40
TOKEN = "ghs_faketoken123"


def bid(n: int) -> str:
    return f"b-20261220-{n:06x}"


def staging(n: int) -> str:
    return f"{n:x}".rjust(40, "c")


class FakeLandGit:
    """Scriptable landing git: ``branches`` maps batch id -> sha; ``push_main`` calls are recorded."""

    def __init__(self, trunk: str = BASE) -> None:
        self.trunk = trunk
        self.branches: Dict[str, Optional[str]] = {}
        self.commit = True
        self.ff = True
        self.landed = False  # staging already an ancestor of trunk
        self.push_code = 0
        self.pushes: List[Tuple[str, str]] = []

    def fetch_trunk(self, trunk: str) -> str:
        return self.trunk

    def fetch_branch(self, batch_id: str) -> Optional[str]:
        return self.branches.get(batch_id)

    def has_commit(self, sha: str) -> bool:
        return self.commit

    def is_ancestor(self, base: str, sha: str) -> bool:
        return self.landed if sha == self.trunk else self.ff

    def push_main(self, sha: str, token: str) -> ExecResult:
        self.pushes.append((sha, token))
        if self.push_code == 0:
            self.trunk = sha
        return ExecResult(self.push_code, "", "boom")


class FakeTokens:
    def __init__(self, fail: Optional[str] = None) -> None:
        self.fail = fail

    def token_for(self, slug: str) -> str:
        if self.fail:
            raise TokenError(self.fail)
        return TOKEN


@dataclass
class LandRig:
    lander: Lander
    store: Any
    journal: OracleStore
    forge: FakeForge
    git: FakeLandGit
    tokens: FakeTokens
    cfg: RepoCfg
    audit: Path
    repo: str = REPO

    def step(self) -> Any:
        report = SimpleNamespace(notes=[])
        self.lander.step(self.repo, self.cfg, report)
        return report

    def queue(self) -> Any:
        return self.store.load(self.repo)

    def batch(self, n: int = 1) -> Any:
        return next(b for b in self.queue().batches if b.id == bid(n))

    def states(self, n: int = 1) -> List[str]:
        queue = self.queue()
        return [e.state for e in queue.entries if e.pr // 100 == n]

    def journal_set(self, n: int = 1, **kw: Any) -> None:
        journal = self.journal.load(self.repo)
        for entry in journal.entries:
            if entry.parent_id == bid(n):
                for key, value in kw.items():
                    setattr(entry, key, value)
        self.journal.save(journal)

    def edit(self, **kw: Any) -> None:
        with self.store.transaction(self.repo) as queue:
            for key, value in kw.items():
                setattr(queue, key, value)


def _oracle_entry(n: int) -> OracleEntry:
    return OracleEntry(parent_id=bid(n), staging_sha=staging(n), base_sha=BASE, members=[],
                       seed="s" * 32, would_land_at="2026-12-20T11:50:00Z", state="match",
                       ci_verdict="ok")


def land_rig(tmp_path: Path, batches: int = 1, slug: str = f"o/{REPO}", repo: str = REPO) -> LandRig:
    """``batches`` would_land batches (two members each, prs ``100n``/``100n+1``), journal match/ok."""
    clock = FixedClock(NOW)
    state = tmp_path / "state"
    entries, queue_batches, prs = [], [], {}
    for n in range(1, batches + 1):
        members = []
        for k in range(2):
            pr, sha = 100 * n + k, f"{100 * n + k:040x}"
            entries.append(make_entry(pr=pr, head_sha=sha, state="ready", batch_id=bid(n)))
            members.append({"pr": pr, "head_sha": sha})
            prs[pr] = facts(head_sha=sha)
        queue_batches.append(Batch(id=bid(n), base_sha=BASE, staging_sha=staging(n),
                                   members=members, state="would_land", nonce="n" * 32,
                                   started_at="2026-12-20T11:00:00Z", worktree="",
                                   finished_at="2026-12-20T11:50:00Z"))
    store = seed_queue(state, repo, entries, clock)
    with store.transaction(repo) as queue:
        queue.batches.extend(queue_batches)
    journal = OracleStore(state / "oracle")
    journal.save(Journal(repo, "2026-12-19T12:00:00Z",
                         entries=[_oracle_entry(n) for n in range(1, batches + 1)]))
    git, forge, tokens = FakeLandGit(), FakeForge(prs), FakeTokens()
    git.branches = {bid(n): staging(n) for n in range(1, batches + 1)}
    audit = tmp_path / "audit"
    lander = Lander(LandDeps(store, journal, forge, lambda r: git, tokens, clock, audit))
    return LandRig(lander, store, journal, forge, git, tokens, RepoCfg(slug, tmp_path / "clone"),
                   audit, repo)


def land_dispatcher(tmp_path: Path, rig: LandRig, land: int, lander: Any,
                    git: Optional[FakeStagingGit] = None) -> Dispatcher:
    """A Dispatcher over the rig's store; ``git`` is shared by every call when given."""
    cfg = make_cfg(tmp_path, repos={REPO: RepoCfg(f"o/{REPO}", tmp_path / "clone")}, land=land)
    clock = rig.lander.d.clock
    counter = iter(range(1, 10_000))

    def uuid() -> str:
        return f"{next(counter):x}".ljust(32, "0")

    inbox = Inbox(tmp_path / "inbox", clock, uuid)
    deps = Deps(cfg, rig.store, inbox, rig.forge, lambda repo: git or FakeStagingGit(),
                FakeProPort(), clock, uuid, lander=lander)
    return Dispatcher(deps)
