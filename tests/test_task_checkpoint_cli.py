"""task-checkpoint.py CLI: work roots, prereqs, unknown outcomes, HEAD binding, stop, causes."""
import json
import os

from _task_checkpoint_helpers import cli, commit_file, git, make_repo, tasks_dir


def started(tmp_path, *extra, slug="t1"):
    repo = make_repo(tmp_path / "repo")
    res = cli(tmp_path, "start", slug, "--workdir", str(repo), *extra)
    assert res.returncode == 0, res.stderr
    return repo


def test_start_refuses_tmp_roots(tmp_path):
    link = tmp_path / "link"
    os.symlink("/tmp", link)
    for target in ("/tmp", str(link), "/dev/shm"):
        if target == "/dev/shm" and not os.path.isdir(target):
            continue
        res = cli(tmp_path, "start", "t1", "--workdir", target, env={"TMPDIR": "/nonexistent"})
        assert res.returncode == 5, (target, res.stderr)
    assert not tasks_dir(tmp_path).exists()


def test_tmpdir_root_only_warns(tmp_path):
    repo = make_repo(tmp_path / "repo")
    res = cli(tmp_path, "start", "t1", "--workdir", str(repo))
    assert res.returncode == 0 and "TMPDIR" in res.stderr


def test_missing_workdir_exits_5(tmp_path):
    assert cli(tmp_path, "start", "t1", "--workdir", str(tmp_path / "nope")).returncode == 5


def test_duplicate_start_step_without_start_and_corrupt_json(tmp_path):
    repo = started(tmp_path)
    assert cli(tmp_path, "start", "t1", "--workdir", str(repo)).returncode == 2
    assert cli(tmp_path, "step", "ghost", "s1").returncode == 2
    (tasks_dir(tmp_path) / "bad.json").write_text("{not json", encoding="utf-8")
    res = cli(tmp_path, "resume", "bad")
    assert res.returncode == 2 and "bad.json" in res.stderr


def test_unknown_prereq_spec_exits_2(tmp_path):
    repo = make_repo(tmp_path / "repo")
    res = cli(tmp_path, "start", "t1", "--workdir", str(repo), "--prereq", "rm -rf /")
    assert res.returncode == 2


def test_failed_cmd_prereq_and_never_executed(tmp_path):
    marker = tmp_path / "marker"
    started(tmp_path, "--prereq", "cmd:no-such-tool-xyz", "--prereq", f"cmd:touch {marker}")
    res = cli(tmp_path, "resume", "t1")
    assert res.returncode == 4 and "prereq FAILED: cmd:no-such-tool-xyz" in res.stdout
    assert not marker.exists()


def test_passing_prereqs_resume_ok(tmp_path):
    started(tmp_path, "--prereq", "cmd:git", "--prereq", "disk:0")
    res = cli(tmp_path, "resume", "t1")
    assert res.returncode == 0 and "Resume at:" in res.stdout


def test_begin_step_is_reported_as_unknown_outcome(tmp_path):
    started(tmp_path)
    assert cli(tmp_path, "step", "t1", "push", "--begin", "--next", "check push").returncode == 0
    res = cli(tmp_path, "resume", "t1")
    assert "UNKNOWN OUTCOME push: verify by hand, do not retry" in res.stdout
    assert "Resume at: check push" in res.stdout
    for line in res.stdout.splitlines():
        assert "retry" not in line or "do not retry" in line
    cli(tmp_path, "step", "t1", "push")
    assert "UNKNOWN OUTCOME" not in cli(tmp_path, "resume", "t1").stdout
    steps = json.loads((tasks_dir(tmp_path) / "t1.json").read_text())["steps"]
    assert [(s["id"], s["status"]) for s in steps] == [("push", "done")]


def test_verify_is_bound_to_head(tmp_path):
    repo = started(tmp_path)
    assert cli(tmp_path, "verify", "t1").returncode == 7
    assert cli(tmp_path, "step", "t1", "s1").returncode == 0
    assert cli(tmp_path, "verify", "t1").returncode == 0
    commit_file(repo, "b")
    assert cli(tmp_path, "verify", "t1").returncode == 7
    cli(tmp_path, "step", "t1", "s2")
    assert cli(tmp_path, "verify", "t1").returncode == 0
    git(repo, "-c", "commit.gpgsign=false", "commit", "-q", "--amend", "-m", "amended")
    assert cli(tmp_path, "verify", "t1").returncode == 7
    assert cli(tmp_path, "step", "t1", "s3").returncode == 0
    assert cli(tmp_path, "verify", "t1").returncode == 0


def test_verify_started_step_does_not_count(tmp_path):
    started(tmp_path)
    cli(tmp_path, "step", "t1", "s1", "--begin")
    assert cli(tmp_path, "verify", "t1").returncode == 7


def test_verify_bad_roots_exit_2(tmp_path):
    started(tmp_path, slug="gone")
    (tmp_path / "plain").mkdir()
    empty = make_repo(tmp_path / "empty", commit=False)
    for slug, root in (("plain", tmp_path / "plain"), ("empty", empty)):
        assert cli(tmp_path, "start", slug, "--workdir", str(root)).returncode == 0
        assert cli(tmp_path, "verify", slug).returncode == 2, slug
    git(tmp_path / "repo", "mv", "a", "a2")
    os.rename(tmp_path / "repo", tmp_path / "moved")
    assert cli(tmp_path, "verify", "gone").returncode == 2


def test_detached_head_verifies(tmp_path):
    repo = started(tmp_path)
    git(repo, "checkout", "-q", "--detach")
    cli(tmp_path, "step", "t1", "s1")
    assert cli(tmp_path, "verify", "t1").returncode == 0


def test_stop_blocks_further_steps(tmp_path):
    started(tmp_path)
    cli(tmp_path, "step", "t1", "s1")
    assert cli(tmp_path, "stop", "t1").returncode == 0
    res = cli(tmp_path, "step", "t1", "s2")
    assert res.returncode == 3
    steps = json.loads((tasks_dir(tmp_path) / "t1.json").read_text())["steps"]
    assert [s["id"] for s in steps] == ["s1"]


def test_cause_line_follows_boot_epoch(tmp_path):
    started(tmp_path)
    cli(tmp_path, "step", "t1", "s1", env={"CK_TASK_NOW": "1000"})
    after = cli(tmp_path, "resume", "t1", env={"CK_TASK_BOOT_EPOCH": "2000"})
    assert "host restarted since the last step" in after.stdout
    before = cli(tmp_path, "resume", "t1", env={"CK_TASK_BOOT_EPOCH": "500"})
    assert "no restart detected (process stop or host cap)" in before.stdout
    bad = cli(tmp_path, "resume", "t1", env={"CK_TASK_BOOT_EPOCH": "bad"})
    assert bad.returncode == 0 and "cause:" not in bad.stdout


def test_done_removes_task_from_list(tmp_path):
    started(tmp_path)
    cli(tmp_path, "step", "t1", "s1", "--next", "more")
    assert "t1 Resume at: more" in cli(tmp_path, "list").stdout
    assert cli(tmp_path, "done", "t1").returncode == 0
    assert cli(tmp_path, "list").stdout == ""


def test_list_skips_corrupt_files_and_honours_max(tmp_path):
    repo = make_repo(tmp_path / "repo")
    for i in range(5):
        cli(tmp_path, "start", f"t{i}", "--workdir", str(repo))
    (tasks_dir(tmp_path) / "bad.json").write_text("{", encoding="utf-8")
    res = cli(tmp_path, "list", "--max", "3")
    assert res.returncode == 0 and len(res.stdout.splitlines()) == 3
