from __future__ import annotations

import pytest

from claudekit.queue.dispatch_ports import subprocess_run
from claudekit.queue.reaper import reap
from claudekit.queue.reaper_git import GitReaper
from tests.queue_flow.helpers.fakes import NOW
from tests.queue_flow.helpers.gitfix import GitFix
from tests.queue_flow.helpers.reaper_fakes import OLD, make_batch, queue_of

BID = "b-20261220-abcdef"
FOREIGN = "b-20260101-abcdef"


@pytest.fixture
def fix(tmp_path):
    return GitFix(tmp_path)


def staged(fix, batch_id, pr):
    git = fix.staging()
    sha = fix.make_pr(pr, {f"f{pr}.txt": "x\n"})
    tree = git.open_tree(batch_id, fix.base0)
    assert git.merge(tree, sha)
    head = git.tree_head(tree)
    git.push_batch(tree, batch_id)
    return tree, head


def test_reap_removes_only_the_terminal_batch(fix):
    tree, head = staged(fix, BID, 1)
    foreign_tree, foreign_head = staged(fix, FOREIGN, 2)
    trunk = fix.trunk_sha()
    batch = make_batch(BID, staging_sha=head, worktree=str(tree), finished_at=OLD)
    reaper = GitReaper(fix.clone, subprocess_run, fix.env)
    rep = reap(queue_of(batch), reaper, fix.clone, NOW)
    assert not rep.skipped and len(rep.removed) == 3
    assert not tree.exists()
    refs = fix.origin_refs()
    assert f"queue/batch-{BID}" not in refs and f"queue/batch-{FOREIGN}" in refs
    local = fix.git("for-each-ref", "refs/heads/queue/", cwd=fix.clone)
    assert BID not in local and FOREIGN in local
    assert foreign_tree.exists() and fix.trunk_sha() == trunk
    assert fix.git("rev-parse", f"queue/batch-{FOREIGN}", cwd=fix.clone).strip() == foreign_head


def test_remote_tip_and_worktrees_parse(fix):
    tree, head = staged(fix, BID, 1)
    reaper = GitReaper(fix.clone, subprocess_run, fix.env)
    assert reaper.remote_tip(f"queue/batch-{BID}") == head
    assert reaper.remote_tip("queue/batch-missing") is None
    assert reaper.local_branches() == {f"queue/batch-{BID}": head}
    assert reaper.worktrees()[tree.resolve()] == f"queue/batch-{BID}"
