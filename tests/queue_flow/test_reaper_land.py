from __future__ import annotations

import pytest

from claudekit.queue.reaper import reap, tree_path
from tests.queue_flow.helpers.reaper_fakes import (
    CLONE,
    NOW,
    FakeReaperGit,
    make_batch,
    queue_of,
)

BID = "b-20261220-aaaaaa"
BRANCH = f"queue/batch-{BID}"


def _run(state, **kw):
    git = FakeReaperGit()
    git.add_batch(BID, tree=True)
    batch = make_batch(state=state, worktree=str(tree_path(CLONE, BID)))
    rep = reap(queue_of(batch), git, CLONE, NOW, **kw)
    return git, rep


def test_keep_would_land_keeps_branch_and_worktree():
    git, rep = _run("would_land", keep_would_land=True)
    assert git.calls == [] and not rep.removed
    assert BRANCH in git.local


def test_default_reaps_would_land_as_today():
    git, rep = _run("would_land")
    assert git.calls == [("worktree", str(tree_path(CLONE, BID))), ("remote", BRANCH),
                         ("local", BRANCH)]
    assert len(rep.removed) == 3


def test_false_reaps_would_land():
    git, _ = _run("would_land", keep_would_land=False)
    assert ("local", BRANCH) in git.calls


@pytest.mark.parametrize("state", ["landed", "red", "cancelled"])
@pytest.mark.parametrize("keep", [True, False])
def test_other_terminal_states_reaped_either_way(state, keep):
    git, rep = _run(state, keep_would_land=keep)
    assert ("local", BRANCH) in git.calls and len(rep.removed) == 3
