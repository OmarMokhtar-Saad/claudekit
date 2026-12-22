"""Rig for the Bisector: scripted failing runner, recording git, seeded 4-PR bisecting batch."""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from claudekit.queue.bisect import Bisector
from claudekit.queue.bisect_state import StateStore
from claudekit.queue.dispatch_reconcile import Waits
from claudekit.queue.schema_types import Batch
from tests.queue_flow.helpers.fakes import FixedClock, make_entry, seed_queue

REPO = "demo"
BID = "b-20261220-abc123"
BASE = "a" * 40
STAGING = "b" * 40
NONCE = "c" * 32
TESTS = ["tests/a.py::t1", "tests/a.py::t2"]


def head(pr: int) -> str:
    return f"{pr:x}" * 40


class Crash(Exception):
    """Simulated process death inside a port call."""


class FakeFailingPro:
    """``exit_for(batch_id, sha)`` scripts the exit code of every run; calls are recorded."""

    def __init__(self, exit_for: Callable[[str, str], int]) -> None:
        self.exit_for = exit_for
        self.calls: List[Tuple[str, str, str, Tuple[str, ...]]] = []
        self.runs: Dict[str, Tuple[str, str]] = {}  # batch_id -> (sha, nonce)
        self.busy = False
        self.crash_after_call = False
        self.reply_state: Optional[str] = None  # None=done, or running / lost
        self.stale_nonce = False
        self.unreachable = False
        self.suspended = False

    def failing(self, batch_id: str, sha: str, nonce: str, tests: Sequence[str]) -> Dict[str, Any]:
        self.calls.append((batch_id, sha, nonce, tuple(tests)))
        if self.unreachable:
            from claudekit.queue.pro_client import ProUnreachable
            raise ProUnreachable("ssh_failed")
        if self.crash_after_call:
            self.crash_after_call = False
            raise Crash()
        if self.busy:
            return {"ok": False, "kind": "busy"}
        self.runs[batch_id] = (sha, nonce)
        return {"ok": True, "kind": "ok"}

    def status(self, batch_id: str, nonce: Optional[str] = None) -> Dict[str, Any]:
        if self.unreachable:
            from claudekit.queue.pro_client import ProUnreachable
            raise ProUnreachable("ssh_failed")
        if batch_id not in self.runs:
            return {"ok": True, "kind": "ok", "failing": None}
        sha, run_nonce = self.runs[batch_id]
        state = self.reply_state or "done"
        result = None
        if state == "done":
            code = self.exit_for(batch_id, sha)
            result = {"nonce": run_nonce, "sha": sha, "exit": code, "failed_tests": list(TESTS[:1])}
            if self.suspended:
                result.update(exit=125, suspended=True, infra_fault=True, failed_tests=[])
        reported = "0" * 32 if self.stale_nonce else run_nonce
        return {"ok": True, "kind": "ok",
                "failing": {"state": state, "nonce": reported, "sha": sha, "result": result}}

    @property
    def probe_calls(self) -> List[Tuple[str, str, str, Tuple[str, ...]]]:
        return [c for c in self.calls if c[0] != BID]


class RecordingGit:
    """StagingGit subset: records every call; tree_head is a hash of the merged shas."""

    def __init__(self) -> None:
        self.calls: List[Tuple[str, ...]] = []
        self.merged: Dict[Path, List[str]] = {}
        self.heads: Dict[str, str] = {}  # tree batch id -> head sha
        self.conflict_shas: set = set()
        self.crash_in_merge = False

    def open_tree(self, batch_id: str, base: str) -> Path:
        self.calls.append(("open_tree", batch_id, base))
        tree = Path("/nonexistent") / batch_id
        self.merged[tree] = [base]
        return tree

    def merge(self, tree: Path, sha: str) -> bool:
        self.calls.append(("merge", sha))
        if self.crash_in_merge:
            self.crash_in_merge = False
            raise Crash()
        if sha in self.conflict_shas:
            return False
        self.merged[tree].append(sha)
        return True

    def tree_head(self, tree: Path) -> str:
        sha = hashlib.sha1("|".join(self.merged[tree]).encode()).hexdigest()
        self.heads[tree.name] = sha
        return sha

    def push_batch(self, tree: Path, batch_id: str) -> None:
        self.calls.append(("push_batch", batch_id))

    def close_tree(self, tree: Path) -> None:
        self.calls.append(("close_tree", tree.name))

    def names(self) -> List[str]:
        return [c[0] for c in self.calls]


class Rig:
    def __init__(self, tmp_path: Path, exit_for: Optional[Callable[[str, str], int]] = None,
                 attempts: Sequence[int] = (0, 0, 0, 0), tests: Sequence[str] = TESTS,
                 heartbeat_s: int = 600,
                 unreachable_cap_s: Optional[int] = None) -> None:
        self.clock = FixedClock()
        entries = [make_entry(pr=i + 1, head_sha=head(i + 1), state="ready", batch_id=BID,
                              attempts=a, failure_reason="red_batch", failed_tests=list(tests))
                   for i, a in enumerate(attempts)]
        self.store = seed_queue(tmp_path / "state", REPO, entries)
        with self.store.transaction(REPO) as queue:
            queue.batches.append(Batch(
                id=BID, base_sha=BASE, staging_sha=STAGING, state="bisecting", nonce=NONCE,
                members=[{"pr": e.pr, "head_sha": e.head_sha} for e in entries],
                started_at="2026-12-20T11:00:00Z", worktree=""))
        self.pro = FakeFailingPro(exit_for or (lambda batch_id, sha: 0))
        self.git = RecordingGit()
        self.sidecar = StateStore(tmp_path / "bisect")
        self.heartbeat_s = heartbeat_s
        self.unreachable_cap_s = unreachable_cap_s
        self.bisector = self.make()

    def make(self) -> Bisector:
        return Bisector(self.store, self.pro, self.git, self.sidecar, self.clock,  # type: ignore[arg-type]
                        Waits(self.heartbeat_s, self.unreachable_cap_s or self.heartbeat_s))

    def run(self, bisector: Optional[Bisector] = None, limit: int = 60):
        bisector = bisector or self.bisector
        for _ in range(limit):
            result = bisector.step(REPO)
            if result.kind != "wait":
                return result
        raise AssertionError("bisect did not finish")

    def queue(self):
        return self.store.load(REPO)

    def entry(self, pr: int):
        return next(e for e in self.queue().entries if e.pr == pr)


def bad_pr(pr: int, git: RecordingGit) -> Callable[[str, str], int]:
    """Exit 1 iff the run's tree contains PR ``pr`` (the parent run always counts as red)."""
    def exit_for(batch_id: str, sha: str) -> int:
        if batch_id == BID:
            return 1
        merged = next(m for t, m in git.merged.items() if git.heads.get(t.name) == sha)
        return 1 if head(pr) in merged else 0
    return exit_for


def red_rig(tmp_path, pr=3, **kw):
    rig = Rig(tmp_path, **kw)
    rig.pro.exit_for = bad_pr(pr, rig.git)
    return rig
