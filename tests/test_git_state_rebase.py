"""R2 `rebase-dependent`: real worktrees whose unpushed commits overlap, real hook."""
from __future__ import annotations

import subprocess

import pytest
from _git_state_fixtures import (
    IDENT,
    commit,
    escape_and_minimal,
    g,
    make_repo,
    make_repo_no_remote,
    verdict,
)
from _worktree_fixtures import clean_env


@pytest.fixture
def dependent(tmp_path):
    """Worktree b is built on a's unpushed commit."""
    r = make_repo(tmp_path)
    commit(r["a"], "a1")
    g(r["b"], "reset", "-q", "--hard", "a")
    return r


def test_dependent_worktree_denies_rebase(dependent):
    verdict("git rebase main", dependent["a"], 2, "rebase-dependent")


def test_independent_worktrees_allow_rebase(tmp_path):
    r = make_repo(tmp_path)
    commit(r["a"], "a1")
    commit(r["b"], "b1")
    verdict("git rebase main", r["a"], 0)


def test_pushed_commits_allow_rebase(dependent):
    g(dependent["a"], "push", "-q", "origin", "a")
    verdict("git rebase main", dependent["a"], 0)


@pytest.mark.parametrize("flag", ["--abort", "--continue", "--skip", "--quit"])
def test_control_forms_are_allowed(dependent, flag):
    verdict("git rebase " + flag, dependent["a"], 0)


def test_two_operand_form_targets_the_second_operand(dependent):
    verdict("git rebase main a", dependent["main"], 2, "rebase-dependent")


def test_single_worktree_is_unchanged(tmp_path):
    r = make_repo(tmp_path, worktrees=())
    commit(r["main"], "m1")
    verdict("git rebase main", r["main"], 0)


def test_over_cap_fails_closed(dependent):
    stream = "".join(
        "commit refs/heads/big\ncommitter t <t@e.com> %d +0000\ndata 1\nx\n%s\n"
        % (1700000000 + i, "from refs/heads/a^0" if i == 0 else "")
        for i in range(5100))
    subprocess.run(["git", "fast-import", "--quiet"], cwd=dependent["main"],
                   input=stream.encode(), check=True, env=dict(clean_env(), **IDENT))
    verdict("git rebase main big", dependent["b"], 2)


def _import_big(repo):
    stream = "".join(
        "commit refs/heads/big\ncommitter t <t@e.com> %d +0000\ndata 1\nx\n%s\n"
        % (1700000000 + i, "from refs/heads/a^0" if i == 0 else "")
        for i in range(5100))
    subprocess.run(["git", "fast-import", "--quiet"], cwd=repo["main"],
                   input=stream.encode(), check=True, env=dict(clean_env(), **IDENT))


def test_no_remote_refs_means_no_dependency_probe(tmp_path):
    r = make_repo_no_remote(tmp_path)
    commit(r["a"], "a1")
    verdict("git rebase main", r["a"], 0)


def test_no_remote_over_cap_fails_closed_like_a_remote(tmp_path):
    r = make_repo_no_remote(tmp_path)
    commit(r["a"], "a1")
    _import_big(r)
    verdict("git rebase main big", r["b"], 2)


def test_never_fetched_remote_skips_the_probe(tmp_path):
    """A configured remote with no tracking refs behaves like no remote (local trunk base)."""
    r = make_repo_no_remote(tmp_path)
    g(r["main"], "remote", "add", "origin", str(tmp_path / "nowhere.git"))
    commit(r["a"], "a1")
    verdict("git rebase main", r["a"], 0)


def test_escape_minimal_and_no_command_echo(dependent, tmp_path):
    escape_and_minimal("git rebase main", dependent["a"], tmp_path, "rebase-dependent")
