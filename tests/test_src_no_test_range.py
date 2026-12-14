"""Default range selection and fail-open behavior of src-no-test.py."""

import shutil

from src_no_test_helpers import SCRIPT, commit, git, make_clone, make_repo, run_script


def _src(repo):
    return commit(repo, {"src/app.py": "x = 1\n"})


def test_branch_src_only_warns(tmp_path):
    work = make_clone(tmp_path)
    git(work, "checkout", "-q", "-b", "feat")
    _src(work)
    out = run_script(work).stdout
    assert "src-without-test" in out and "src/app.py" in out


def test_known_limit_tests_pushed_earlier_stay_silent(tmp_path):
    work = make_clone(tmp_path)
    git(work, "checkout", "-q", "-b", "feat")
    commit(work, {"tests/test_app.py": "def test_a(): pass\n"})
    git(work, "push", "-q", "-u", "origin", "feat")
    _src(work)
    proc = run_script(work)
    assert proc.returncode == 0
    assert proc.stdout == ""


def test_main_with_unpushed_commits_warns_then_silent(tmp_path):
    work = make_clone(tmp_path)
    _src(work)
    assert "src-without-test" in run_script(work).stdout
    git(work, "push", "-q", "origin", "main")
    proc = run_script(work)
    assert proc.returncode == 0
    assert proc.stdout == ""


def test_fresh_clone_empty_range_is_silent(tmp_path):
    work = make_clone(tmp_path)
    proc = run_script(work)
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, "", "")


def test_fallback_local_main(tmp_path):
    repo = make_repo(tmp_path / "r")
    git(repo, "checkout", "-q", "-b", "feat")
    _src(repo)
    assert "src-without-test" in run_script(repo).stdout


def test_fallback_upstream_then_silent(tmp_path):
    repo = make_repo(tmp_path / "r", branch="trunk")
    base = git(repo, "rev-parse", "HEAD")
    _src(repo)
    assert run_script(repo).stdout == ""
    remote = tmp_path / "remote.git"
    remote.mkdir()
    git(remote, "init", "-q", "--bare")
    git(repo, "remote", "add", "origin", str(remote))
    git(repo, "push", "-q", "origin", "%s:refs/heads/trunk" % base)
    git(repo, "fetch", "-q", "origin")
    git(repo, "branch", "--set-upstream-to=origin/trunk")
    assert "src-without-test" in run_script(repo).stdout


def test_detached_head_with_origin_main_warns(tmp_path):
    work = make_clone(tmp_path)
    git(work, "checkout", "-q", "-b", "feat")
    _src(work)
    git(work, "checkout", "-q", "--detach")
    assert "src-without-test" in run_script(work).stdout


def test_non_git_dir_fails_open(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    proc = run_script(plain)
    assert proc.returncode == 0
    assert proc.stdout == ""


def test_bad_range_fails_open_with_note(tmp_path):
    repo = make_repo(tmp_path / "r")
    base = git(repo, "rev-parse", "HEAD")
    c1 = _src(repo)
    proc = run_script(repo, "--range=nope..HEAD")
    assert proc.returncode == 0 and proc.stdout == ""
    assert "skipped" in proc.stderr and "Traceback" not in proc.stderr
    assert "src-without-test" in run_script(repo, "--range", "%s..%s" % (base, c1)).stdout


def test_import_failure_fails_open_with_note(tmp_path):
    repo = make_repo(tmp_path / "r")
    base = git(repo, "rev-parse", "HEAD")
    c1 = _src(repo)
    solo = tmp_path / "solo"
    solo.mkdir()
    shutil.copy(str(SCRIPT), str(solo / "src-no-test.py"))
    rng = "%s..%s" % (base, c1)
    proc = run_script(repo, "--range", rng, script=solo / "src-no-test.py")
    assert proc.returncode == 0 and proc.stdout == ""
    assert "skipped" in proc.stderr and "Traceback" not in proc.stderr
    assert "src-without-test" in run_script(repo, "--range", rng).stdout
