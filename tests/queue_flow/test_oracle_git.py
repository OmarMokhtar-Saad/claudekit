"""OracleGit: exact argv with a recording RunEnv, and real refs against a bare origin."""
from __future__ import annotations

import pytest

from claudekit.queue.dispatch_ports import subprocess_run
from claudekit.queue.oracle_git import OracleGit
from claudekit.queue.staging_git import StagingGitError
from tests.queue_flow.helpers.dispatch_fakes import FakeRunEnv
from tests.queue_flow.helpers.gitfix import GitFix

SHA = "a" * 40
RUN = "b-20261220-abcdef"


def _fake():
    run = FakeRunEnv()
    return run, OracleGit(None, run, {})


def test_argv_exact_and_no_force():
    run, git = _fake()
    git.pin(RUN, SHA)
    git.push_sha(SHA, RUN)
    git.unpin(RUN)
    argvs = run.argvs()
    assert argvs[0] == ["git", "update-ref", f"refs/queue/oracle/{RUN}", SHA]
    assert argvs[1][-4:] == ["push", "--quiet", "origin", f"{SHA}:refs/heads/queue/batch-{RUN}"]
    assert argvs[2] == ["git", "update-ref", "-d", f"refs/queue/oracle/{RUN}"]
    flat = [a for argv in argvs for a in argv]
    assert "--force" not in flat and "-f" not in flat and not any(a.startswith("+") for a in flat)


@pytest.mark.parametrize("sha,rid", [("zz", RUN), (SHA, "main"), (SHA, "b-1-2")])
def test_ids_validated_before_any_process(sha, rid):
    run, git = _fake()
    with pytest.raises(StagingGitError) as err:
        git.push_sha(sha, rid)
    assert err.value.kind == "bad_id" and run.calls == []


def test_push_pin_unpin_against_real_origin(tmp_path):
    fix = GitFix(tmp_path)
    git = OracleGit(fix.clone, subprocess_run, fix.env)
    sha = fix.base0
    git.push_sha(sha, RUN)
    heads = fix.git("ls-remote", "--heads", str(fix.origin), cwd=fix.root)
    assert f"{sha}\trefs/heads/queue/batch-{RUN}" in heads
    git.pin(RUN, sha)
    refs = fix.git("for-each-ref", "--format=%(refname)", "refs/queue/", cwd=fix.clone)
    assert f"refs/queue/oracle/{RUN}" in refs
    git.unpin(RUN)
    assert fix.git("for-each-ref", "refs/queue/", cwd=fix.clone).strip() == ""


def test_has_commit(tmp_path):
    fix = GitFix(tmp_path)
    git = OracleGit(fix.clone, subprocess_run, fix.env)
    assert git.has_commit(fix.base0) is True
    assert git.has_commit("f" * 40) is False
