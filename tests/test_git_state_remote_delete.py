"""C2: `push <remote> --delete X` / `:X` that would lose commits held nowhere else is denied.

Before this change every remote delete was rc 0.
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
    """feat is pushed, then deleted locally: its only copy is `origin/feat`."""
    r = make_repo(tmp_path, worktrees=())
    branch_at_new_commit(r["main"], "feat")
    g(r["main"], "tag", "t")
    g(r["main"], "push", "-q", "origin", "feat")
    g(r["main"], "branch", "-D", "feat")
    return r


@pytest.mark.parametrize("command", [
    "git push origin --delete feat",
    "git push -d origin feat",
    "git push origin :feat",
    "git push origin --delete refs/heads/feat",
    "git push origin --del feat",
    "git push origin --dele feat",
])
def test_remote_delete_of_sole_copy_is_denied(repo, command):
    """Old behaviour: rc 0."""
    verdict(command, repo["main"], 2, RULE)


@pytest.mark.parametrize("command", [
    "git push origin :nope",
    "git push -n origin :feat",
    "git push --dry-run origin --delete feat",
    "git push origin :refs/tags/t",
])
def test_harmless_remote_deletes_are_allowed(repo, command):
    verdict(command, repo["main"], 0)


def test_branch_still_local_is_allowed(repo):
    g(repo["main"], "branch", "feat", "origin/feat")
    verdict("git push origin :feat", repo["main"], 0)


def test_merged_branch_is_allowed(repo):
    g(repo["main"], "push", "-q", "origin", "origin/feat:refs/heads/main")
    verdict("git push origin --delete feat", repo["main"], 0)


def test_url_remote_is_allowed(repo):
    verdict("git push %s --delete feat" % repo["origin"], repo["main"], 0)


def test_escape_minimal_and_cwd_change(repo, tmp_path):
    escape_and_minimal("git push origin :feat", repo["main"], tmp_path, RULE)
    verdict("cd %s && git push origin :feat" % repo["main"], repo["main"], 2,
            "state-cwd-changed")


@pytest.mark.parametrize("command", [
    "git push origin --delete x",
    "git push -d origin x",
    "git push origin :x",
])
def test_missing_helper_fails_closed_for_remote_deletes(repo, tmp_path, command):
    lone = tmp_path / "lone"
    lone.mkdir()
    shutil.copy(HOOK, lone / HOOK.name)
    verdict(command, repo["main"], 2, "state-unreadable", hook=lone / HOOK.name)
    verdict("git push origin main", repo["main"], 0, hook=lone / HOOK.name)
