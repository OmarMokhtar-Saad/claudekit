"""Which batches may be retried: the changed-file check and its inputs (C0-C7)."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest

from claudekit.cli.queue.runner import real_exec
from claudekit.queue.runner_config import ConfigError
from claudekit.queue.runner_retry import RetryRun, _with_conftests, changed_in_batch
from queue_flow.helpers.gitfix import GitFix
from queue_flow.helpers.retry_rig import HookExec, retries, retry_rig, run_retry
from queue_flow.helpers.runner_fakes import SHA, make_runner


def test_c0_real_git_tells_edited_from_untouched(tmp_path):
    fix = GitFix(tmp_path)
    fix.advance_trunk({"tests/test_a.py": "a\n", "tests/test_b.py": "b\n"})
    fix.git("checkout", "-q", "--detach", cwd=fix.clone)
    sha = fix.commit({"tests/test_a.py": "edited\n"})
    rig = make_runner(tmp_path, repo_dir=str(fix.clone))
    deps = replace(rig.work_deps(), exec=real_exec)
    run = RetryRun(deps, SimpleNamespace(worktree=fix.clone, sha=sha), {}, 0)
    assert changed_in_batch(run, ["tests/test_a.py"]) is True
    assert changed_in_batch(run, ["tests/test_b.py"]) is False


def test_c1_changed_test_file_is_not_retried(tmp_path):
    rig, job = retry_rig(tmp_path, changed="tests/test_a.py\0")
    assert run_retry(rig, job)["exit"] == 1
    assert len(retries(rig)) == 0
    [diff] = [c for c in rig.exec.calls if "diff" in c]
    assert diff[-4:] == ["--", ":(literal)conftest.py", ":(literal)tests/conftest.py",
                         ":(literal)tests/test_a.py"]


@pytest.mark.parametrize("change", ["edit", "delete"])
def test_c0_real_git_conftest_change_counts(tmp_path, change):
    fix = GitFix(tmp_path)
    fix.advance_trunk({"tests/conftest.py": "a\n", "tests/test_a.py": "a\n"})
    fix.git("checkout", "-q", "--detach", cwd=fix.clone)
    if change == "delete":
        (fix.clone / "tests/conftest.py").unlink()
    sha = fix.commit({"tests/conftest.py": "edited\n"} if change == "edit" else {})
    rig = make_runner(tmp_path, repo_dir=str(fix.clone))
    deps = replace(rig.work_deps(), exec=real_exec)
    run = RetryRun(deps, SimpleNamespace(worktree=fix.clone, sha=sha), {}, 0)
    assert changed_in_batch(run, ["tests/test_a.py"]) is True


def test_with_conftests_covers_every_ancestor_once():
    assert _with_conftests(["tests/a/test_x.py", "tests/test_y.py"]) == [
        "conftest.py", "tests/a/conftest.py", "tests/a/test_x.py", "tests/conftest.py",
        "tests/test_y.py"]


@pytest.mark.parametrize("step", ["fetch", "merge-base", "diff"])
def test_c2_git_failure_is_not_retried(tmp_path, step):
    rig, job = retry_rig(tmp_path, broken=step)
    assert run_retry(rig, job)["exit"] == 1
    assert len(retries(rig)) == 0


def test_c3_failed_file_missing_from_the_worktree(tmp_path):
    rig, job = retry_rig(tmp_path, files=())
    assert run_retry(rig, job)["exit"] == 1
    assert len(retries(rig)) == 0


def test_c4_no_exec_is_not_a_fault_and_not_retried(tmp_path):
    rig, job = retry_rig(tmp_path)
    assert run_retry(rig, job, exec=None)["exit"] == 1
    assert len(retries(rig)) == 0


def test_c5_switch_off_means_no_retry_and_no_git(tmp_path):
    rig, job = retry_rig(tmp_path)
    assert rig.cfg.retry_failed_once is True
    rig.cfg = replace(rig.cfg, retry_failed_once=False)
    assert run_retry(rig, job)["exit"] == 1
    assert len(retries(rig)) == 0 and rig.exec.calls == []


def test_c5_switch_must_be_a_bool(tmp_path):
    with pytest.raises(ConfigError):
        make_runner(tmp_path, retry_failed_once="no")


def test_c6_batch_already_on_trunk_is_not_retried(tmp_path):
    rig, job = retry_rig(tmp_path)
    rig.exec = HookExec(base=SHA)
    assert run_retry(rig, job)["exit"] == 1
    assert len(retries(rig)) == 0


def test_c7_lease_lost_during_the_git_step(tmp_path):
    rig, job = retry_rig(tmp_path)
    rig.exec = HookExec(on_diff=rig.cfg.lock_path.unlink)
    body = run_retry(rig, job)
    assert (body["exit"], body["lost"]) == (126, True)
    assert len(retries(rig)) == 0
