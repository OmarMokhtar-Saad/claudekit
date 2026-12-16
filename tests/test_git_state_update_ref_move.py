"""C1: a plain `update-ref <branch> <new>` that would drop commits held nowhere else is denied.

Before this change every plain move was rc 0 (a documented residual).
"""
from __future__ import annotations

import shutil

import pytest
from _git_state_fixtures import (
    HOOK,
    branch_at_new_commit,
    escape_and_minimal,
    g,
    make_repo,
    verdict,
)

RULE = "branch-unpushed-destroy"


@pytest.fixture
def repo(tmp_path):
    r = make_repo(tmp_path, worktrees=())
    branch_at_new_commit(r["main"], "feat")
    g(r["main"], "tag", "t")
    return r


@pytest.mark.parametrize("command", [
    "git update-ref refs/heads/feat main",
    "git update-ref -m why refs/heads/feat main",
    "git update-ref --no-deref refs/heads/feat main",
])
def test_move_that_loses_unpushed_commits_is_denied(repo, command):
    """Old behaviour: rc 0."""
    verdict(command, repo["main"], 2, RULE)


def test_move_with_old_value_is_denied(repo):
    """Old behaviour: rc 0."""
    old = g(repo["main"], "rev-parse", "feat").stdout.strip()
    verdict("git update-ref refs/heads/feat main " + old, repo["main"], 2, RULE)


def test_head_move_with_attached_branch_is_denied(repo):
    """Old behaviour: rc 0."""
    g(repo["main"], "checkout", "-q", "feat")
    verdict("git update-ref HEAD main", repo["main"], 2, RULE)


def test_no_deref_head_move_is_allowed(repo):
    """Only HEAD detaches; the branch keeps its commits."""
    g(repo["main"], "checkout", "-q", "feat")
    verdict("git update-ref --no-deref HEAD main", repo["main"], 0)


def test_fast_forward_is_allowed(repo):
    tree = g(repo["main"], "rev-parse", "feat^{tree}").stdout.strip()
    new = g(repo["main"], "commit-tree", tree, "-p", "feat", "-m", "n").stdout.strip()
    verdict("git update-ref refs/heads/feat " + new, repo["main"], 0)


@pytest.mark.parametrize("command", [
    "git update-ref refs/heads/newbranch main",
    "git update-ref refs/tags/t main",
])
def test_create_and_non_branch_refs_are_allowed(repo, command):
    verdict(command, repo["main"], 0)


def test_pushed_branch_move_is_allowed(repo):
    g(repo["main"], "push", "-q", "origin", "feat")
    verdict("git update-ref refs/heads/feat main", repo["main"], 0)


def test_pushed_branch_move_to_unresolvable_value_is_allowed(repo):
    """The decision table: state-unreadable only when X holds unique commits."""
    g(repo["main"], "push", "-q", "origin", "feat")
    verdict("git update-ref refs/heads/feat $NEW", repo["main"], 0)
    verdict("git update-ref refs/heads/feat $(git commit-tree x)", repo["main"], 0)


def test_merged_branch_move_is_allowed(repo):
    g(repo["main"], "push", "-q", "origin", "feat:main")
    verdict("git update-ref refs/heads/feat main", repo["main"], 0)


def test_delete_is_still_denied(repo):
    verdict("git update-ref -d refs/heads/feat", repo["main"], 2, RULE)


@pytest.mark.parametrize("value", ["doesnotexist", "$NEW"])
def test_unresolvable_value_on_unique_branch_is_unreadable(repo, value):
    verdict("git update-ref refs/heads/feat " + value, repo["main"], 2, "state-unreadable")


def test_escape_minimal_and_no_command_echo(repo, tmp_path):
    escape_and_minimal("git update-ref refs/heads/feat main", repo["main"], tmp_path, RULE)


def test_missing_helper_fails_closed_for_moves(repo, tmp_path):
    lone = tmp_path / "lone"
    lone.mkdir()
    shutil.copy(HOOK, lone / HOOK.name)
    hook = lone / HOOK.name
    verdict("git update-ref refs/heads/x main", repo["main"], 2, "state-unreadable", hook=hook)
    verdict("git push origin main", repo["main"], 0, hook=hook)
