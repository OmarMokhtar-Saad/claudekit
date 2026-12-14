"""R1 `stash-foreign` and `state-cwd-changed`: real worktrees, real stash stack, real hook."""
from __future__ import annotations

import shutil

import pytest
from _git_state_fixtures import (
    HOOK,
    escape_and_minimal,
    fake_git_dir,
    g,
    make_repo,
    run_guard,
    stash,
    verdict,
)


@pytest.fixture
def repo(tmp_path):
    """b stashes first, a stashes second: stash@{0} is a's, stash@{1} is b's."""
    r = make_repo(tmp_path)
    stash(r["b"], "from-b")
    stash(r["a"], "from-a")
    return r


@pytest.mark.parametrize("command,code", [
    ("git stash pop", 2),
    ("git stash pop stash@{0}", 2),
    ("git stash apply stash@{0}", 2),
    ("git stash drop", 2),
    ("git stash drop stash@{0}", 2),
    ("git stash pop stash@{1}", 0),
    ("git stash apply stash@{1}", 0),
    ("git stash drop stash@{1}", 0),
    ("git stash pop 1", 0),
    ("git stash pop --index stash@{1}", 0),
    ("git stash pop stash@{9}", 2),
    ("git stash pop no-such-ref", 2),
    ("git stash branch nb stash@{0}", 2),
    ("git stash branch nb", 2),
    ("git stash branch nb stash@{1}", 0),
    ("git stash list", 0),
    ("git stash show stash@{0}", 0),
])
def test_stash_ownership_matrix_from_worktree_b(repo, command, code):
    verdict(command, repo["b"], code, "stash-foreign" if code else None)


def test_resolves_a_revision_operand_to_its_entry(repo):
    sha = g(repo["b"], "rev-parse", "stash@{1}").stdout.strip()
    verdict("git stash pop " + sha, repo["b"], 0)
    foreign = g(repo["b"], "rev-parse", "stash@{0}").stdout.strip()
    verdict("git stash pop " + foreign, repo["b"], 2, "stash-foreign")


def test_single_worktree_is_unchanged(tmp_path):
    r = make_repo(tmp_path, worktrees=())
    stash(r["main"])
    verdict("git stash pop", r["main"], 0)


def test_detached_head_is_denied(repo):
    g(repo["b"], "checkout", "-q", "--detach")
    verdict("git stash pop stash@{1}", repo["b"], 2, "stash-foreign")


def test_c_dir_is_honoured(repo):
    g(repo["a"], "stash", "drop", "-q")  # a's entry gone; only b's remains at stash@{0}
    verdict("git -C %s stash pop" % repo["b"], repo["a"], 0)
    verdict("git -C %s stash pop" % repo["a"], repo["b"], 2, "stash-foreign")


def test_free_text_subject_is_an_over_block_with_escape(tmp_path):
    r = make_repo(tmp_path)
    (r["b"] / "README").write_text("free\n")
    sha = g(r["b"], "stash", "create").stdout.strip()
    g(r["b"], "checkout", "-q", "--", "README")
    g(r["b"], "stash", "store", "-m", "free text", sha)
    escape_and_minimal("git stash pop", r["b"], tmp_path, "stash-foreign")


def test_entry_owned_by_deleted_branch_is_denied(tmp_path):
    r = make_repo(tmp_path)
    stash(r["a"])
    g(r["main"], "worktree", "remove", "--force", str(r["a"]))
    g(r["main"], "branch", "-D", "a")
    verdict("git stash pop", r["b"], 2, "stash-foreign")


def test_escape_minimal_and_no_command_echo(repo, tmp_path):
    escape_and_minimal("git stash pop", repo["b"], tmp_path, "stash-foreign")
    p = run_guard("git stash pop stash@{0}  # zzsecretmarker", repo["b"])
    assert p.returncode == 2 and "zzsecretmarker" not in p.stderr
    assert "blocked" not in p.stderr.lower()


@pytest.mark.parametrize("command,code", [
    ("cd {a} && git stash pop", 2),
    ("cd {a}; git stash pop", 2),
    ("(cd {a}; git stash pop)", 2),
    ("pushd {a} && git stash drop", 2),
    ("cd {a} && bash -c 'git stash pop'", 2),
    ("cd {a} && git status", 0),
    ("cd {a} && git stash list", 0),
    ("git -C {a} stash pop", 0),
])
def test_cd_prefixed_state_command_is_denied(repo, command, code):
    rule = "state-cwd-changed" if command.startswith(("cd", "(", "pushd")) else "stash-foreign"
    verdict(command.format(a=repo["a"]), repo["b"], code, rule if code else None)


def test_cd_sanctioned_rewrite_uses_dash_c(tmp_path):
    r = make_repo(tmp_path)
    stash(r["a"])
    verdict("cd %s && git stash pop" % r["a"], r["b"], 2, "state-cwd-changed")
    verdict("git -C %s stash pop" % r["a"], r["b"], 0)


def test_cd_into_single_worktree_is_still_denied(tmp_path):
    r = make_repo(tmp_path, worktrees=())
    stash(r["main"])
    verdict("cd %s && git stash pop" % r["main"], tmp_path, 2, "state-cwd-changed")


def test_fake_git_fails_closed(repo, tmp_path):
    path = "%s:%s" % (fake_git_dir(tmp_path), __import__("os").environ["PATH"])
    verdict("git stash pop", repo["b"], 2, "state-unreadable", extra_env={"PATH": path})


def test_missing_sibling_helper_fails_closed_only_for_state_commands(repo, tmp_path):
    lone = tmp_path / "lone"
    lone.mkdir()
    shutil.copy(HOOK, lone / HOOK.name)
    hook = lone / HOOK.name
    verdict("git stash pop", repo["b"], 2, "state-unreadable", hook=hook)
    verdict("git status", repo["b"], 0, hook=hook)
