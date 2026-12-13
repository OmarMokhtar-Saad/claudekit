"""R3 `branch-unpushed-destroy`: real branches with and without unpushed commits, real hook."""
from __future__ import annotations

import pytest
from _git_state_fixtures import branch_at_new_commit, escape_and_minimal, g, make_repo, verdict


@pytest.fixture
def repo(tmp_path):
    r = make_repo(tmp_path, worktrees=())
    branch_at_new_commit(r["main"], "feat")
    return r


@pytest.mark.parametrize("command", [
    "git branch -D feat",
    "git branch --delete --force feat",
    "git branch -d -f feat",
    "git branch -f feat main",
    "git checkout -B feat",
    "git switch -C feat",
])
def test_destroying_unpushed_branch_is_denied(repo, command):
    verdict(command, repo["main"], 2, "branch-unpushed-destroy")


def test_pushed_branch_is_allowed(repo):
    g(repo["main"], "push", "-q", "origin", "feat")
    verdict("git branch -D feat", repo["main"], 0)


def test_merged_into_another_local_branch_is_allowed(repo):
    g(repo["main"], "merge", "-q", "--ff-only", "feat")
    verdict("git branch -D feat", repo["main"], 0)


def test_reachable_from_other_branch_without_merge(repo):
    g(repo["main"], "branch", "other", "feat")
    verdict("git branch -D feat", repo["main"], 0)


def test_other_branch_one_commit_behind_still_denies(repo):
    g(repo["main"], "branch", "other", "feat~1")
    verdict("git branch -D feat", repo["main"], 2, "branch-unpushed-destroy")


def test_plain_delete_is_left_to_git(repo):
    verdict("git branch -d feat", repo["main"], 0)


def test_nonexistent_branch_is_allowed(repo):
    verdict("git branch -D nope", repo["main"], 0)


def test_cd_prefix_is_denied(repo):
    verdict("cd %s && git branch -D feat" % repo["main"], repo["main"], 2, "state-cwd-changed")


def test_escape_minimal_and_no_command_echo(repo, tmp_path):
    escape_and_minimal("git branch -D feat", repo["main"], tmp_path, "branch-unpushed-destroy")
