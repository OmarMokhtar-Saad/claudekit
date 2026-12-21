"""Reaper policy: delete the staging worktree and branches of finished dispatcher batches.

Pure policy over a ``ReaperGit`` port. Only things the dispatcher created, named by a terminal
batch, whose tip still equals the recorded sha, are removed. Never raises.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional, Protocol, Sequence

from claudekit.queue.schema_types import Batch, Queue

REAPABLE = ("red", "would_land", "landed", "cancelled")
PREFIX = "queue/batch-"


@dataclass(frozen=True)
class Target:
    branch: str
    sha: Optional[str]


class ReaperGit(Protocol):
    def local_branches(self) -> Dict[str, str]: ...
    def worktrees(self) -> Dict[Path, str]: ...
    def remove_worktree(self, path: Path) -> None: ...
    def remote_tip(self, branch: str) -> Optional[str]: ...
    def delete_remote(self, branch: str) -> None: ...
    def delete_local(self, branch: str) -> None: ...


@dataclass
class ReapReport:
    removed: List[str] = field(default_factory=list)
    skipped: Dict[str, str] = field(default_factory=dict)


def tree_path(clone: Path, batch_id: str) -> Path:
    return clone.parent / f"{clone.name}-wt-batch-{batch_id}"


def default_targets(batch: Batch) -> Sequence[Target]:
    return [Target(f"{PREFIX}{batch.id}", batch.staging_sha or None)]


def _finished(batch: Batch) -> Optional[datetime]:
    if not batch.finished_at:
        return None
    try:
        return datetime.strptime(batch.finished_at, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc)
    except ValueError:
        return None


def _resolved(path: Path) -> Path:
    try:
        return path.resolve()
    except OSError:
        return path


def _reap_tree(batch: Batch, git: ReaperGit, clone: Path, rep: ReapReport) -> bool:
    """Remove the batch worktree; False means the batch must be left alone."""
    if not batch.worktree:
        return True
    expected = tree_path(clone, batch.id)
    if _resolved(Path(batch.worktree)) != _resolved(expected):
        rep.skipped[batch.worktree] = "worktree_path"
        return False
    for path, branch in git.worktrees().items():
        if _resolved(path) != _resolved(expected):
            continue
        if branch != f"{PREFIX}{batch.id}":
            rep.skipped[str(path)] = "worktree_branch"
            return False
        git.remove_worktree(path)
        rep.removed.append(f"worktree:{path}")
    return True


def _reap_target(target: Target, git: ReaperGit, rep: ReapReport) -> None:
    if not target.branch.startswith(PREFIX):
        rep.skipped[target.branch] = "foreign_branch"
        return
    tip = git.local_branches().get(target.branch)
    if tip is None:
        return
    if target.sha is not None and tip != target.sha:
        rep.skipped[target.branch] = "moved"
        return
    if target.sha is None:
        rep.skipped[target.branch] = "no_sha"
    else:
        remote = git.remote_tip(target.branch)
        if remote == target.sha:
            git.delete_remote(target.branch)
            rep.removed.append(f"remote:{target.branch}")
        elif remote is not None:
            rep.skipped[target.branch] = "moved"
            return
    git.delete_local(target.branch)
    rep.removed.append(f"local:{target.branch}")


def _reap_batch(batch: Batch, git: ReaperGit, clone: Path,
                branches_of: Callable[[Batch], Sequence[Target]], rep: ReapReport) -> None:
    if not _reap_tree(batch, git, clone, rep):
        return
    for target in branches_of(batch):
        try:
            _reap_target(target, git, rep)
        except Exception as exc:  # one failing target must not stop the rest
            rep.skipped[target.branch] = f"error:{type(exc).__name__}"


def reap(queue: Queue, git: ReaperGit, clone: Path, now: datetime, grace_s: int = 3600,
         max_age_s: int = 604800,
         branches_of: Callable[[Batch], Sequence[Target]] = default_targets,
         keep_would_land: bool = False) -> ReapReport:
    rep = ReapReport()
    for batch in queue.batches:
        if batch.created_by != "dispatcher" or batch.state not in REAPABLE:
            continue
        if keep_would_land and batch.state == "would_land":
            continue  # landing still needs its branch and worktree
        done = _finished(batch)
        if done is None:
            continue
        age = (now - done).total_seconds()
        if age > max_age_s:
            rep.skipped[f"{PREFIX}{batch.id}"] = "too_old"
        elif age >= grace_s:
            try:
                _reap_batch(batch, git, clone, branches_of, rep)
            except Exception as exc:
                rep.skipped[f"{PREFIX}{batch.id}"] = f"error:{type(exc).__name__}"
    return rep
