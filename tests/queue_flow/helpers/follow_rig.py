"""Dispatcher rig over a seeded 4-PR ``bisecting`` batch, with scripted runner, git and reaper."""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any, Dict, Sequence

from claudekit.queue.dispatch_ports import DiffInfo
from claudekit.queue.schema_types import Batch
from tests.queue_flow.helpers.bisect_rig import (
    BASE,
    BID,
    NONCE,
    STAGING,
    TESTS,
    FakeFailingPro,
    RecordingGit,
    bad_pr,
    head,
)
from tests.queue_flow.helpers.dispatch_fakes import Rig
from tests.queue_flow.helpers.fakes import make_entry
from tests.queue_flow.helpers.reaper_fakes import FakeReaperGit

STARTED = "2026-12-20T11:00:00Z"


class FollowGit(RecordingGit):
    def fetch_trunk(self, trunk: str) -> str:
        return BASE

    def fetch_pr(self, pr: int) -> str:
        return head(pr)

    def diff(self, base: str, sha: str) -> DiffInfo:
        return DiffInfo()


class FollowPro(FakeFailingPro):
    def start(self, batch_id: str, sha: str, nonce: str) -> Dict[str, Any]:
        return {"ok": True, "kind": "ok", "verb": "start"}

    def cancel(self, batch_id: str) -> Dict[str, Any]:
        return {"ok": True, "kind": "ok", "verb": "cancel"}


class FollowRig(Rig):
    def __init__(self, tmp_path: Path, culprit: int = 3, members: Sequence[int] = (1, 2, 3, 4),
                 **cfg: Any) -> None:
        entries = [make_entry(pr=pr, head_sha=head(pr), state="bisecting", batch_id=BID,
                              ready_at=STARTED, failure_reason="red_batch",
                              failed_tests=list(TESTS)) for pr in members]
        super().__init__(tmp_path, entries, batch_cap=4, **cfg)
        with self.store.transaction("demo") as queue:
            queue.batches.append(Batch(
                id=BID, base_sha=BASE, staging_sha=STAGING, state="bisecting", nonce=NONCE,
                members=[{"pr": e.pr, "head_sha": e.head_sha} for e in entries],
                started_at=STARTED, worktree="", created_by="dispatcher"))
        self.fgit = FollowGit()
        self.fpro = FollowPro(bad_pr(culprit, self.fgit))
        self.reaper = FakeReaperGit()
        deps = self.disp.d
        deps.pro, deps.git_for = self.fpro, lambda repo: self.fgit  # type: ignore[assignment]
        deps.reaper_for = lambda repo: self.reaper

    def batch(self, batch_id: str = BID) -> Batch:
        return next(b for b in self.queue().batches if b.id == batch_id)

    def drive(self, limit: int = 60) -> Any:
        """Tick until the seeded batch leaves ``bisecting``; return the last report."""
        for _ in range(limit):
            report = self.tick(1)
            if self.batch().state != "bisecting":
                return report
        raise AssertionError("bisect did not finish")

    def later(self, seconds: int) -> None:
        self.clock.moment += timedelta(seconds=seconds)
