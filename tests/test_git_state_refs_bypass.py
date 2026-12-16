"""Code-review false-allows in the ref-writer guard (value options, HEAD, bundles, globs)."""
from __future__ import annotations

import sys

import pytest
from _git_state_fixtures import HOOK, branch_at_new_commit, g, make_repo, verdict

sys.path.insert(0, str(HOOK.parent))
import git_state  # noqa: E402

RULE = "branch-unpushed-destroy"


@pytest.fixture
def repo(tmp_path):
    r = make_repo(tmp_path, worktrees=())
    branch_at_new_commit(r["main"], "feat")
    return r


@pytest.mark.parametrize("command", [
    "git update-ref -dm why refs/heads/feat",
    "git update-ref -d -m why refs/heads/feat",
    "git update-ref --delete -m why refs/heads/feat",
    "git update-ref -m why refs/heads/feat HEAD",
    "git fetch --depth 1 . +main:feat",
    "git fetch -j 4 . +main:feat",
    "git fetch -fj 4 . main:feat",
    "git fetch --filter blob:none . +main:feat",
    "git fetch --upload-pack x . +main:feat",
    "git push -o x . +main:feat",
    "git push --push-option foo . +main:feat",
    "git push --receive-pack x . +main:feat",
    "git push --repo x . +main:feat",
    "git push --exec x . :feat",
    "git fetch origin +main:feat",
    "git fetch --force origin main:feat",
    "git fetch -f origin main:refs/heads/feat",
    "git fetch . '+refs/heads/*:refs/heads/f*'",
    "git fetch origin '+refs/heads/*:refs/heads/*'",
])
def test_bypass_forms_are_denied(repo, command):
    verdict(command, repo["main"], 2, RULE)


def test_update_ref_delete_head_denies_the_current_branch(repo):
    g(repo["main"], "checkout", "-q", "feat")
    verdict("git update-ref -d HEAD", repo["main"], 2, RULE)
    verdict("git update-ref -d --no-deref HEAD", repo["main"], 2, RULE)


def test_update_ref_delete_head_on_a_pushed_branch_is_allowed(repo):
    verdict("git update-ref -d HEAD", repo["main"], 0)


@pytest.mark.parametrize("command", [
    "git fetch origin",
    "git fetch origin main",
    "git fetch origin main:feat",
    "git fetch origin main:newbranch",
    "git fetch --depth 1 origin",
    "git fetch -j 4 origin",
    "git fetch origin '+refs/heads/*:refs/remotes/origin/*'",
    "git fetch . '+refs/heads/*:refs/heads/zz*'",
    "git pull",
    "git push origin feat",
    "git push origin +main:feat",
    "git push origin :feat",
    "git push -o x origin feat",
])
def test_everyday_forms_stay_allowed(repo, command):
    verdict(command, repo["main"], 0)


@pytest.mark.parametrize("args,target", [
    (["--empty", "drop", "main"], None),
    (["--empty", "drop", "main", "feat"], "feat"),
    (["-C", "2", "main", "feat"], "feat"),
    (["--whitespace", "fix", "main", "feat"], "feat"),
    (["-s", "ours", "main", "feat"], "feat"),
    (["--strategy", "ours", "main", "feat"], "feat"),
    (["-X", "theirs", "main", "feat"], "feat"),
    (["--strategy-option", "theirs", "main", "feat"], "feat"),
    (["--onto", "x", "main", "feat"], "feat"),
    (["--empty=drop", "main", "feat"], "feat"),
])
def test_rebase_target_skips_option_values(args, target):
    assert git_state.rebase_target(args) == {"target": target}
