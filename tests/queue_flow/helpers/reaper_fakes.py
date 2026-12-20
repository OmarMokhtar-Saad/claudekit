"""Fake ``ReaperGit`` that records every mutating call, plus batch/queue builders."""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Tuple

from claudekit.queue.reaper import tree_path
from claudekit.queue.schema_types import Batch, Queue
from tests.queue_flow.helpers.fakes import NOW

CLONE = Path("/work/clone")
SHA = "c" * 40
OTHER = "d" * 40
OLD = "2026-12-20T10:00:00Z"  # two hours before NOW


class FakeReaperGit:
    def __init__(self) -> None:
        self.local: Dict[str, str] = {}
        self.remote: Dict[str, str] = {}
        self.trees: Dict[Path, str] = {}
        self.calls: List[Tuple[str, str]] = []
        self.fail_on: Optional[Tuple[str, str]] = None

    def add_batch(self, batch_id: str, sha: str = SHA, tree: bool = False) -> None:
        branch = f"queue/batch-{batch_id}"
        self.local[branch] = sha
        self.remote[branch] = sha
        if tree:
            self.trees[tree_path(CLONE, batch_id)] = branch

    def _mutate(self, kind: str, target: str) -> None:
        if self.fail_on == (kind, target):
            raise RuntimeError("boom")
        self.calls.append((kind, target))

    def local_branches(self) -> Dict[str, str]:
        return dict(self.local)

    def worktrees(self) -> Dict[Path, str]:
        return dict(self.trees)

    def remove_worktree(self, path: Path) -> None:
        self._mutate("worktree", str(path))
        del self.trees[path]

    def remote_tip(self, branch: str) -> Optional[str]:
        return self.remote.get(branch)

    def delete_remote(self, branch: str) -> None:
        self._mutate("remote", branch)
        del self.remote[branch]

    def delete_local(self, branch: str) -> None:
        self._mutate("local", branch)
        del self.local[branch]


def make_batch(batch_id: str = "b-20261220-aaaaaa", state: str = "red", **kw) -> Batch:
    fields = dict(id=batch_id, base_sha=SHA, staging_sha=SHA, members=[], state=state,
                  nonce="n", started_at=OLD, worktree="", finished_at=OLD,
                  created_by="dispatcher")
    fields.update(kw)
    return Batch(**fields)


def queue_of(*batches: Batch) -> Queue:
    return Queue(repo="demo", batches=list(batches))


__all__ = ["CLONE", "NOW", "OLD", "OTHER", "SHA", "FakeReaperGit", "make_batch", "queue_of"]
