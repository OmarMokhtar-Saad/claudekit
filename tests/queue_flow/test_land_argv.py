"""LandGit builds the exact push argv; the token travels in the environment only."""
from __future__ import annotations

import base64
from pathlib import Path

import pytest

from claudekit.queue import land_git
from claudekit.queue.land_git import LandGit
from claudekit.queue.staging_git import StagingGitError
from tests.queue_flow.helpers.dispatch_fakes import FakeRunEnv

SHA = "a" * 40
TOKEN = "ghs_FAKE_TOKEN_123"
BID = "b-20261220-abcdef"


def make(run: FakeRunEnv) -> LandGit:
    return LandGit(Path("/clone"), run, {"PATH": "/bin"})


def test_push_argv_is_exact_and_bare() -> None:
    run = FakeRunEnv()
    make(run).push_main(SHA, TOKEN)
    assert run.argvs() == [["git", "push", "origin", f"{SHA}:refs/heads/main"]]
    assert run.calls[0][1] == Path("/clone")


def test_push_argv_has_no_force_flag() -> None:
    run = FakeRunEnv()
    make(run).push_main(SHA, TOKEN)
    for arg in run.argvs()[0]:
        assert "force" not in arg and arg != "-f" and not arg.startswith("+")
        assert "--force-with-lease" not in arg


def test_helper_env_carries_token_in_gh_token_only() -> None:
    run = FakeRunEnv()
    make(run).push_main(SHA, TOKEN)
    env = run.calls[0][3]
    assert env["GH_TOKEN"] == TOKEN
    assert all(TOKEN not in a for a in run.argvs()[0])
    assert env["GIT_CONFIG_COUNT"] == "2"
    assert env["GIT_CONFIG_KEY_0"] == env["GIT_CONFIG_KEY_1"] == "credential.helper"
    assert env["GIT_CONFIG_VALUE_0"] == ""
    assert env["GIT_CONFIG_VALUE_1"] == "!gh auth git-credential"
    assert env["GIT_TERMINAL_PROMPT"] == "0"


def test_extraheader_env_puts_token_only_in_config_value() -> None:
    env = land_git.push_env(TOKEN, "extraheader")
    b64 = base64.b64encode(f"x-access-token:{TOKEN}".encode()).decode()
    assert env["GIT_CONFIG_COUNT"] == "1"
    assert env["GIT_CONFIG_KEY_0"] == "http.https://github.com/.extraheader"
    assert env["GIT_CONFIG_VALUE_0"] == f"AUTHORIZATION: basic {b64}"
    assert not [k for k, v in env.items() if TOKEN in v]


def test_extraheader_mode_leaves_argv_unchanged() -> None:
    run = FakeRunEnv()
    LandGit(Path("/clone"), run, {}, auth="extraheader").push_main(SHA, TOKEN)
    assert run.argvs() == [["git", "push", "origin", f"{SHA}:refs/heads/main"]]
    assert all(TOKEN not in a for a in run.argvs()[0])


def test_default_mode_is_helper() -> None:
    assert land_git.PUSH_AUTH == "helper"


def test_unknown_auth_mode_is_refused() -> None:
    with pytest.raises(ValueError):
        land_git.push_env(TOKEN, "bogus")


@pytest.mark.parametrize("bad", ["", "xyz", "--force", "a" * 39, "A" * 40, "main"])
def test_non_hex_sha_refused_before_any_process(bad: str) -> None:
    run = FakeRunEnv()
    with pytest.raises(StagingGitError):
        make(run).push_main(bad, TOKEN)
    assert run.calls == []


def test_push_returns_exec_result() -> None:
    run = FakeRunEnv().on("push", code=1, stderr="rejected")
    res = make(run).push_main(SHA, TOKEN)
    assert res.returncode == 1 and res.stderr == "rejected"


def test_missing_remote_branch_returns_none() -> None:
    run = FakeRunEnv().on("fetch", code=128, stderr="fatal: couldn't find remote ref x")
    assert make(run).fetch_branch(BID) is None


def test_other_fetch_failure_raises() -> None:
    run = FakeRunEnv().on("fetch", code=128, stderr="fatal: unable to access")
    with pytest.raises(StagingGitError):
        make(run).fetch_branch(BID)


def test_fetch_branch_returns_sha_and_uses_queue_ref() -> None:
    run = FakeRunEnv().on("rev-parse", stdout=SHA + "\n")
    assert make(run).fetch_branch(BID) == SHA
    assert f"refs/heads/queue/batch-{BID}" in run.argvs()[0]


def test_bad_batch_id_refused() -> None:
    run = FakeRunEnv()
    with pytest.raises(StagingGitError):
        make(run).fetch_branch("../x")
    assert run.calls == []


def test_has_commit_and_is_ancestor() -> None:
    assert make(FakeRunEnv().on("cat-file", code=1)).has_commit(SHA) is False
    run = FakeRunEnv()
    assert make(run).has_commit(SHA) is True
    assert make(run).is_ancestor(SHA, "b" * 40) is True
    assert run.argvs()[-1] == ["git", "merge-base", "--is-ancestor", SHA, "b" * 40]
    assert make(FakeRunEnv().on("merge-base", code=1)).is_ancestor(SHA, "b" * 40) is False


def test_fetch_trunk_returns_sha() -> None:
    run = FakeRunEnv().on("rev-parse", stdout=SHA)
    assert make(run).fetch_trunk("main") == SHA
