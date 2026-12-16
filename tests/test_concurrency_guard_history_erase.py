"""C3/C4: commands that erase recovery history (reflog, unreachable objects) are denied.

Before this change every one of the denied forms below was rc 0.
"""
from __future__ import annotations

import shutil

import pytest
from _git_state_fixtures import HOOK, escape_and_minimal, make_repo, verdict

RULE = "history-erase"


@pytest.fixture
def repo(tmp_path):
    return make_repo(tmp_path, worktrees=())


@pytest.mark.parametrize("command", [
    "git reflog expire --expire=now --all",
    "git reflog expire --expire=all --all",
    "git reflog expire --expire-unreachable=now --all",
    "git reflog expire --expire now --all",
    "git reflog expire --expire=0 --all",
    "git reflog expire --expir=now --all",
    "git gc --prune=now",
    "git gc --aggressive --prune=all",
    "git gc --prun=now",
    "git prune",
    "git prune -v",
    "git prune --expire=now",
    "git prune --expire now",
    "git prune --expir=now",
    "git -C . gc --prune=now",
    "git filter-branch -f --tree-filter true HEAD",
    "git filter-branch --force --msg-filter cat",
])
def test_history_erase_forms_are_denied(repo, command):
    p = verdict(command, repo["main"], 2, RULE)
    assert "tree-wide" not in p.stderr


@pytest.mark.parametrize("command", [
    "git gc",
    "git gc --auto",
    "git gc --prune",
    "git gc --prune=2.weeks.ago",
    "git reflog",
    "git reflog show",
    "git reflog delete HEAD@{1}",
    "git reflog expire --all",
    "git reflog expire --expire=90.days.ago --all",
    "git prune -n",
    "git prune --dry-run",
    "git prune --expire=2.weeks.ago",
    "git prune --expire 2.weeks.ago",
    "git filter-branch --tree-filter true HEAD",
    "git worktree prune --expire now",
    "git remote prune origin",
    "git fetch --prune",
])
def test_default_age_and_unrelated_forms_are_allowed(repo, command):
    verdict(command, repo["main"], 0)


def test_escape_and_minimal(repo, tmp_path):
    escape_and_minimal("git gc --prune=now", repo["main"], tmp_path, RULE)


def test_missing_helper_still_denies(repo, tmp_path):
    lone = tmp_path / "lone"
    lone.mkdir()
    shutil.copy(HOOK, lone / HOOK.name)
    verdict("git gc --prune=now", repo["main"], 2, RULE, hook=lone / HOOK.name)
