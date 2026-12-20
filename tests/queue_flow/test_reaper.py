from __future__ import annotations

import pytest

from claudekit.queue.reaper import Target, default_targets, reap, tree_path
from tests.queue_flow.helpers.reaper_fakes import (
    CLONE,
    NOW,
    OLD,
    OTHER,
    SHA,
    FakeReaperGit,
    make_batch,
    queue_of,
)

BID = "b-20261220-aaaaaa"
BRANCH = f"queue/batch-{BID}"


def run(git, *batches, **kw):
    return reap(queue_of(*batches), git, CLONE, NOW, **kw)


def test_terminal_batch_removed_in_order():
    git = FakeReaperGit()
    git.add_batch(BID, tree=True)
    batch = make_batch(worktree=str(tree_path(CLONE, BID)))
    rep = run(git, batch)
    assert git.calls == [("worktree", str(tree_path(CLONE, BID))), ("remote", BRANCH),
                         ("local", BRANCH)]
    assert not rep.skipped and len(rep.removed) == 3


@pytest.mark.parametrize("state", ["building", "testing", "bisecting", "green"])
def test_non_terminal_untouched(state):
    git = FakeReaperGit()
    git.add_batch(BID)
    run(git, make_batch(state=state, finished_at=None))
    assert git.calls == []


def test_other_creator_untouched():
    git = FakeReaperGit()
    git.add_batch(BID)
    run(git, make_batch(created_by="other"))
    assert git.calls == []


def test_foreign_worktree_and_branches_survive():
    git = FakeReaperGit()
    git.add_batch(BID)
    git.add_batch("b-20260101-aaaaaa", OTHER)
    git.local["feature/x"] = OTHER
    git.trees[CLONE.parent / "foreign"] = "feature/x"
    run(git, make_batch())
    assert git.calls == [("remote", BRANCH), ("local", BRANCH)]
    assert "queue/batch-b-20260101-aaaaaa" in git.local and "feature/x" in git.local
    assert CLONE.parent / "foreign" in git.trees


def test_grace_not_elapsed_untouched():
    git = FakeReaperGit()
    git.add_batch(BID)
    run(git, make_batch(), grace_s=3 * 3600)
    assert git.calls == []


def test_repointed_branch_skipped():
    git = FakeReaperGit()
    git.add_batch(BID, OTHER)
    rep = run(git, make_batch())
    assert git.calls == [] and rep.skipped == {BRANCH: "moved"}


def test_remote_repointed_keeps_local():
    git = FakeReaperGit()
    git.add_batch(BID)
    git.remote[BRANCH] = OTHER
    rep = run(git, make_batch())
    assert git.calls == [] and rep.skipped == {BRANCH: "moved"}


def test_worktree_outside_expected_path_skipped():
    git = FakeReaperGit()
    git.add_batch(BID)
    rep = run(git, make_batch(worktree="/elsewhere/wt"))
    assert git.calls == [] and rep.skipped == {"/elsewhere/wt": "worktree_path"}


def test_empty_worktree_still_reaps_branches():
    git = FakeReaperGit()
    git.add_batch(BID)
    run(git, make_batch(worktree=""))
    assert git.calls == [("remote", BRANCH), ("local", BRANCH)]


def test_no_sha_target_local_only():
    git = FakeReaperGit()
    git.add_batch(BID)
    extra = "queue/batch-b-20261220-probe1"
    git.local[extra] = OTHER
    git.remote[extra] = OTHER
    rep = run(git, make_batch(), branches_of=lambda b: [Target(extra, None)])
    assert git.calls == [("local", extra)] and rep.skipped == {extra: "no_sha"}
    assert git.remote[extra] == OTHER


def test_too_old_skipped_without_calls():
    git = FakeReaperGit()
    git.add_batch(BID)
    rep = run(git, make_batch(finished_at="2026-12-01T00:00:00Z"))
    assert git.calls == [] and rep.skipped == {BRANCH: "too_old"}


def test_second_run_makes_no_call():
    git = FakeReaperGit()
    git.add_batch(BID, tree=True)
    batch = make_batch(worktree=str(tree_path(CLONE, BID)))
    run(git, batch)
    git.calls.clear()
    rep = run(git, batch)
    assert git.calls == [] and not rep.removed and not rep.skipped


def test_failing_target_does_not_stop_others():
    git = FakeReaperGit()
    git.add_batch(BID)
    probe = "queue/batch-b-20261220-probe1"
    git.local[probe] = SHA
    git.remote[probe] = SHA
    git.fail_on = ("remote", BRANCH)
    rep = run(git, make_batch(), branches_of=lambda b: [*default_targets(b), Target(probe, SHA)])
    assert git.calls == [("remote", probe), ("local", probe)]
    assert rep.skipped == {BRANCH: "error:RuntimeError"} and BRANCH in git.local


def test_extra_targets_only_when_parent_eligible():
    git = FakeReaperGit()
    probe = "queue/batch-b-20261220-probe1"
    git.local[probe] = SHA
    git.remote[probe] = SHA
    live = make_batch(state="bisecting", finished_at=None)
    run(git, live, branches_of=lambda b: [Target(probe, SHA)])
    assert git.calls == []
    run(git, make_batch(finished_at=OLD), branches_of=lambda b: [Target(probe, SHA)])
    assert git.calls == [("remote", probe), ("local", probe)]
