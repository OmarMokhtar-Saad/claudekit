"""Review residuals: branch value options, remote-less rebase base, update-ref --stdin."""
from __future__ import annotations

import sys

import pytest
from _git_state_fixtures import (
    HOOK,
    branch_at_new_commit,
    commit,
    g,
    make_repo,
    make_repo_no_remote,
    verdict,
)

sys.path.insert(0, str(HOOK.parent))
import git_state  # noqa: E402

RULE = "branch-unpushed-destroy"


@pytest.fixture
def repo(tmp_path):
    r = make_repo(tmp_path, worktrees=())
    branch_at_new_commit(r["main"], "feat")
    return r


@pytest.mark.parametrize("opt", [
    "--contains", "--no-contains", "--merged", "--no-merged", "--points-at", "--sort",
    "--format",
])
def test_value_option_is_not_read_as_the_forced_branch(repo, opt):
    """`feat` is the option's VALUE; the forced name is `fresh`, which does not exist."""
    verdict("git branch -f %s feat fresh" % opt, repo["main"], 0)


def test_short_upstream_value_is_consumed():
    assert git_state.destroyed_branches("branch", ["-f", "-u", "origin/x", "fresh"]) == ["fresh"]
    assert git_state.destroyed_branches(
        "branch", ["-f", "--set-upstream-to", "origin/x", "fresh"]) == ["fresh"]


def test_branch_value_options_still_deny_the_real_victim(repo):
    verdict("git branch -f --contains main feat", repo["main"], 2, RULE)


@pytest.fixture
def stacked(tmp_path):
    """No remote at all: worktree b is built on a's local-only commit."""
    r = make_repo_no_remote(tmp_path)
    commit(r["a"], "a1")
    g(r["b"], "reset", "-q", "--hard", "a")
    return r


def test_no_remote_stack_is_judged_against_local_trunk(stacked):
    verdict("git rebase main", stacked["a"], 2, "rebase-dependent")


def test_never_fetched_remote_stack_is_judged_against_local_trunk(stacked, tmp_path):
    g(stacked["main"], "remote", "add", "origin", str(tmp_path / "nowhere.git"))
    verdict("git rebase main", stacked["a"], 2, "rebase-dependent")


def test_no_remote_rebase_of_trunk_itself_is_allowed(stacked):
    commit(stacked["main"], "m1")
    verdict("git rebase a", stacked["main"], 0)


def test_no_remote_independent_branches_are_allowed(tmp_path):
    r = make_repo_no_remote(tmp_path)
    commit(r["a"], "a1")
    commit(r["b"], "b1")
    verdict("git rebase main", r["a"], 0)


def test_no_remote_and_no_trunk_branch_has_nothing_to_judge(stacked):
    g(stacked["main"], "branch", "-m", "main", "dev")
    verdict("git rebase dev", stacked["a"], 0)


@pytest.mark.parametrize("command", [
    "git update-ref --stdin",
    "git update-ref --stdin -z",
    "printf 'delete refs/heads/feat\\n' | git update-ref --stdin",
])
def test_update_ref_stdin_is_denied_while_a_branch_holds_unpushed_work(repo, command):
    verdict(command, repo["main"], 2, RULE)


def test_update_ref_stdin_is_allowed_when_every_branch_is_pushed(repo):
    g(repo["main"], "push", "-q", "origin", "feat")
    verdict("git update-ref --stdin", repo["main"], 0)


def test_update_ref_stdin_escape_hatch(repo):
    verdict("git update-ref --stdin", repo["main"], 0, extra_env={"CK_ALLOW_BROAD_GIT": "1"})
