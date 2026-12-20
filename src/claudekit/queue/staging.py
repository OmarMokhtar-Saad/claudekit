"""Build the staging branch of a batch: merge every member in queue order over trunk."""
from __future__ import annotations

from typing import List, Sequence, Tuple

from claudekit.queue.dispatch_ports import StagingGit, StagingResult


def build(git: StagingGit, trunk: str, members: Sequence[Tuple[int, str]], batch_id: str,
          push: bool) -> StagingResult:
    """Merge ``members`` (pr, verified head sha) with ``--no-ff``; push only when ``push``.

    A member whose fetched head differs from the verified sha is ``moved``; one that does not
    merge cleanly is ``conflicts``. The temp worktree is always removed, the branch is kept.
    """
    base = git.fetch_trunk(trunk)
    moved: List[int] = []
    keep: List[Tuple[int, str]] = []
    for pr, sha in members:
        if git.fetch_pr(pr) == sha:
            keep.append((pr, sha))
        else:
            moved.append(pr)
    merged: List[int] = []
    conflicts: List[int] = []
    if not keep:
        return StagingResult(base, merged, conflicts, moved)
    tree = git.open_tree(batch_id, base)
    try:
        for pr, sha in keep:
            (merged if git.merge(tree, sha) else conflicts).append(pr)
        staging_sha = git.tree_head(tree)
        if merged and push:
            git.push_batch(tree, batch_id)
    finally:
        git.close_tree(tree)
    return StagingResult(staging_sha if merged else base, merged, conflicts, moved)
