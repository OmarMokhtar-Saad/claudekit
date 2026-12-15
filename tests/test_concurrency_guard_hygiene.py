"""Hygiene of the concurrency-guard test module itself: scratch cleanup and the in-process env."""
import subprocess
import sys
from pathlib import Path

from test_concurrency_guard import run_guard

TESTS = Path(__file__).resolve().parent


def test_default_cwd_scratch_repo_used_to_leak_one_dir_per_process(tmp_path):
    """_default_cwd made a cg-scratch-* repo that nothing removed: one leaked dir per process."""
    tmpdir = tmp_path / "t"
    tmpdir.mkdir()
    code = ("import sys; sys.path.insert(0, %r); import test_concurrency_guard as m; "
            "print(m._default_cwd())" % str(TESTS))
    child = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                           env={"PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
                                "TMPDIR": str(tmpdir)})
    assert child.returncode == 0, child.stderr
    assert [p.name for p in tmpdir.glob("cg-scratch-*")] == []


def test_minimal_profile_reaches_the_in_process_runner():
    """Only the strict test took the in-process path, and strict blocks like the default, so
    dropping os.environ.update(env) in _run_in_process changed nothing."""
    assert run_guard("git add -A", profile="minimal").returncode == 0
    assert run_guard("git add -A", profile="strict").returncode == 2
