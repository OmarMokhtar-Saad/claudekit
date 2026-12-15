"""R3 `branch-unpushed-destroy`: real branches with and without unpushed commits, real hook."""
from __future__ import annotations

import pytest
from _git_state_fixtures import (
    branch_at_new_commit,
    escape_and_minimal,
    g,
    make_repo,
    run_guard,
    verdict,
)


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


@pytest.mark.parametrize("command", [
    "git branch -D -r feat",
    "git branch --remotes -D feat",
    "git branch -rD feat",
    "git branch -dr origin/feat",
])
def test_remote_tracking_delete_is_allowed(repo, command):
    """Deleting remote-tracking refs never loses local commits, so the unpushed local `feat` is safe."""
    verdict(command, repo["main"], 0)


def test_nonexistent_branch_is_allowed(repo):
    verdict("git branch -D nope", repo["main"], 0)


def test_cd_prefix_is_denied(repo):
    verdict("cd %s && git branch -D feat" % repo["main"], repo["main"], 2, "state-cwd-changed")


def test_escape_minimal_and_no_command_echo(repo, tmp_path):
    escape_and_minimal("git branch -D feat", repo["main"], tmp_path, "branch-unpushed-destroy")


@pytest.fixture
def dest(repo):
    branch_at_new_commit(repo["main"], "dest")
    return repo


@pytest.mark.parametrize("command", [
    "git branch -M feat dest",
    "git branch -C feat dest",
    "git branch -m -f feat dest",
    "git branch --move --force feat dest",
    "git branch -c -f feat dest",
])
def test_overwrite_by_rename_or_copy_is_denied(dest, command):
    verdict(command, dest["main"], 2, "branch-unpushed-destroy")


def test_rename_that_destroys_nothing_is_allowed(dest):
    verdict("git branch -m feat dest", dest["main"], 0)       # git refuses without force
    verdict("git branch -M feat fresh-name", dest["main"], 0)  # target does not exist
    g(dest["main"], "push", "-q", "origin", "dest")
    verdict("git branch -M feat dest", dest["main"], 0)       # overwritten branch is pushed


def test_deny_text_explains_the_squash_case(repo):
    p = run_guard("git branch -D feat", repo["main"])
    assert p.returncode == 2
    assert "squash" in p.stderr and "CK_ALLOW_BROAD_GIT" in p.stderr


def test_squash_merged_unpushed_branch_stays_denied_by_design(repo):
    """Pins the rejected `git cherry` design: a squash merge is still denied, escape works."""
    main = repo["main"]
    g(main, "merge", "-q", "--squash", "feat")
    g(main, "commit", "-q", "--allow-empty", "-m", "squash")
    g(main, "push", "-q", "origin", "main")
    verdict("git branch -D feat", main, 2, "branch-unpushed-destroy")
    verdict("git branch -D feat", main, 0, extra_env={"CK_ALLOW_BROAD_GIT": "1"})
