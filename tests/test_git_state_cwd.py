"""P4 finding 1: the guard reads git state from the payload `cwd`, not CLAUDE_PROJECT_DIR."""
from __future__ import annotations

import pytest
from _git_state_fixtures import make_repo, stash, verdict


@pytest.fixture
def repo(tmp_path):
    r = make_repo(tmp_path)
    stash(r["a"], "from-a")
    return r


def test_payload_cwd_beats_project_dir_for_own_stash(repo):
    verdict("git stash pop", repo["a"], 0,
            extra_env={"CLAUDE_PROJECT_DIR": str(repo["b"])},
            payload_extra={"cwd": str(repo["a"])})


def test_payload_cwd_beats_project_dir_for_foreign_stash(repo):
    verdict("git stash pop", repo["b"], 2, "stash-foreign",
            extra_env={"CLAUDE_PROJECT_DIR": str(repo["a"])},
            payload_extra={"cwd": str(repo["b"])})


def test_dash_c_is_joined_to_the_payload_cwd(repo):
    """Control: -C still resolves against the base directory."""
    verdict("git -C %s stash pop" % repo["a"], repo["b"], 0,
            payload_extra={"cwd": str(repo["b"])})


@pytest.mark.parametrize("extra", [{"cwd": 5}, {"cwd": "relative/x"}, {"cwd": "/nonexistent-zz"}])
def test_unusable_payload_cwd_falls_back(repo, extra):
    """Control: an unusable payload cwd keeps the old CLAUDE_PROJECT_DIR behaviour."""
    verdict("git stash pop", repo["b"], 2, "stash-foreign",
            extra_env={"CLAUDE_PROJECT_DIR": str(repo["b"])}, payload_extra=extra)


def test_existing_non_repo_payload_cwd_falls_back(repo, tmp_path):
    """Control: a real directory that is not a repo falls back to env/getcwd too."""
    plain = tmp_path / "plain"
    plain.mkdir()
    verdict("git stash pop", repo["b"], 2, "stash-foreign",
            extra_env={"CLAUDE_PROJECT_DIR": str(repo["b"])},
            payload_extra={"cwd": str(plain)})
