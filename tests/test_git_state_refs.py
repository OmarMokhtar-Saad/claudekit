"""P4 finding 4: `update-ref -d`, `push .` and `fetch .` can delete a local branch."""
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
    "git update-ref -d refs/heads/feat",
    "git update-ref -m why -d refs/heads/feat",
    "git push . :feat",
    "git push . +main:feat",
    "git push --force . main:feat",
    "git push --force-with-lease . main:feat",
    "git push --force-with-lease=feat . main:feat",
    "git push --delete . feat",
    "git fetch . +main:feat",
    "git fetch --force . main:feat",
])
def test_ref_writers_that_destroy_an_unpushed_branch_are_denied(repo, command):
    verdict(command, repo["main"], 2, RULE)


@pytest.mark.parametrize("command", [
    "git update-ref -d refs/tags/t",
    "git update-ref -d refs/heads/nope",
    "git push . main:feat",
    "git push origin :feat",
    "git push origin feat",
    "git fetch origin",
    "git fetch . main:newbranch",
    "git push -n . :feat",
    "git push --dry-run . +main:feat",
    "git push -n --force-with-lease . main:feat",
])
def test_harmless_ref_writers_are_allowed(repo, command):
    verdict(command, repo["main"], 0)


def test_dot_must_be_the_first_operand(repo):
    verdict("git push origin . :feat", repo["main"], 0)


def test_pushed_branch_update_ref_delete_is_allowed(repo):
    g(repo["main"], "push", "-q", "origin", "feat")
    verdict("git update-ref -d refs/heads/feat", repo["main"], 0)


def test_escape_minimal_and_no_command_echo(repo, tmp_path):
    escape_and_minimal("git update-ref -d refs/heads/feat", repo["main"], tmp_path, RULE)


def test_missing_helper_fails_closed_for_ref_writers(repo, tmp_path):
    lone = tmp_path / "lone"
    lone.mkdir()
    shutil.copy(HOOK, lone / HOOK.name)
    hook = lone / HOOK.name
    verdict("git update-ref -d refs/heads/x", repo["main"], 2, "state-unreadable", hook=hook)
    verdict("git push origin main", repo["main"], 0, hook=hook)
    verdict("git fetch origin", repo["main"], 0, hook=hook)


def test_residual_update_ref_move_is_not_guarded(repo):
    """Residual (CONCURRENCY.md): moving a ref with update-ref is documented, not denied."""
    verdict("git update-ref refs/heads/feat HEAD", repo["main"], 0)


def test_residual_update_ref_stdin_is_not_guarded(repo):
    """Residual (CONCURRENCY.md): `update-ref --stdin` batches are documented, not denied."""
    verdict("git update-ref --stdin", repo["main"], 0)


def test_residual_pull_rebase_is_not_guarded(repo):
    """Residual (CONCURRENCY.md): `pull --rebase` is documented, not denied."""
    verdict("git pull --rebase", repo["main"], 0)
