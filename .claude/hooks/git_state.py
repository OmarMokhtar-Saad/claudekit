"""Read-only git state helper for concurrency-guard.py (stdlib only, Python 3.9 syntax).

Pure functions taking `cwd`; no module-level mutable state. Every git call is a list argv
(no shell) with a timeout and `GIT_OPTIONAL_LOCKS=0`. Any failure other than "not a git
repository" raises `StateUnreadable`, which the guard turns into a fail-closed deny.
"""
from __future__ import annotations

import fnmatch
from typing import List, Optional, Sequence, Tuple

from git_state_args import (  # noqa: F401  re-exported public names
    REBASE_CONTROL,
    REBASE_VALUE_LONG,
    REBASE_VALUE_SHORT,
    VALUE_OPTS,
    _flags,
    rebase_target,
)
from git_state_refs import (  # noqa: F401  re-exported public names
    OWNER_RE,
    REV_CAP,
    TIMEOUT,
    NotARepo,
    StateUnreadable,
    _ahead_of_base,
    _git,
    _local_branches,
    _rev_list,
    base_dir,
    branch_exists,
    branch_move_loses,
    current_branch,
    has_remote_refs,
    only_on_branch,
    only_on_remote_branch,
    other_heads,
    remote_names,
    stash_entries,
    stash_owner,
    toplevel,
    unpushed,
    worktrees,
)
from git_state_victims import (  # noqa: F401  re-exported public names
    _branch_victims,
    _head_name,
    _refspec_victims,
    _update_ref_victims,
    destroyed_branches,
    moved_branches,
    remote_deleted_branches,
)


def stash_foreign(cwd: str, ref: Optional[str]) -> bool:
    """True when the stash entry `ref` names is not the current branch's (or HEAD is detached)."""
    if len(worktrees(cwd)) <= 1 or not stash_entries(cwd):
        return False
    current = current_branch(cwd)
    return current is None or stash_owner(cwd, ref) != current


def rebase_dependent(cwd: str, target: Optional[str]) -> bool:
    """True when another worktree's unpushed commits overlap the ones a rebase would move."""
    if len(worktrees(cwd)) <= 1:
        return False
    ahead = _ahead_of_base(cwd)
    if ahead is None:
        return False
    mine = set(ahead(target or current_branch(cwd) or "HEAD"))
    return bool(mine) and any(mine & set(ahead(head)) for head in other_heads(cwd))


def _expand(cwd: str, names: Sequence[str]) -> List[str]:
    """`HEAD` -> the current branch; a `*` pattern -> every matching local branch."""
    found: List[str] = []
    for n in names:
        if n == "HEAD":
            found += [b for b in [current_branch(cwd)] if b]
        elif "*" in n:
            found += [b for b in _local_branches(cwd) if fnmatch.fnmatchcase(b, n)]
        else:
            found.append(n)
    return found


def any_only_on_branch(cwd: str, names: Sequence[str]) -> bool:
    return any(branch_exists(cwd, n) and only_on_branch(cwd, n) for n in _expand(cwd, names))


def any_move_loses(cwd: str, moves: Sequence[Tuple[str, str]]) -> bool:
    """True when `update-ref <branch> <new>` would drop commits held nowhere else."""
    for name, newrev in moves:
        for n in _expand(cwd, [name]):
            # Unique commits first: a pushed or merged branch never needs `newrev` resolved.
            if branch_exists(cwd, n) and only_on_branch(cwd, n):
                if branch_move_loses(cwd, n, newrev):
                    return True
    return False


def any_remote_delete_loses(cwd: str, deletes: Sequence[Tuple[str, str]]) -> bool:
    """True when `push <remote> --delete X` would remove the only copy of some commits."""
    known = remote_names(cwd) if deletes else []
    return any(r in known and only_on_remote_branch(cwd, r, n) for r, n in deletes)
