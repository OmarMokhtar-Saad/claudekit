"""Detector table, advisory text and silent cases for src-no-test.py (real temp git repos)."""

import pytest
from src_no_test_helpers import (
    DETECTOR_TABLE,
    RED_LINE,
    SCRIPT,
    commit,
    load_risk,
    load_script,
    make_repo,
    run_script,
    table_failures,
)


@pytest.fixture
def repo(tmp_path):
    return make_repo(tmp_path / "r")


def _base(repo):
    from src_no_test_helpers import git
    return git(repo, "rev-parse", "HEAD")


def test_table_control():
    assert table_failures(load_script(SCRIPT)) == []


@pytest.mark.parametrize("path,is_test,is_source", DETECTOR_TABLE)
def test_detector_table(path, is_test, is_source):
    mod = load_script(SCRIPT)
    assert mod.is_test_path(path) is is_test
    assert mod.is_source_path(path, load_risk()) is is_source


def test_red_case(repo):
    base = _base(repo)
    c1 = commit(repo, {"src/app.py": "x = 1\n"})
    proc = run_script(repo, "--range", "%s..%s" % (base, c1))
    assert proc.returncode == 0
    assert proc.stderr == ""
    assert proc.stdout == RED_LINE


def test_more_than_three_files(repo):
    base = _base(repo)
    names = ["src/%s.py" % c for c in "abcde"]
    c1 = commit(repo, {n: "x = 1\n" for n in names})
    proc = run_script(repo, "--range", "%s..%s" % (base, c1))
    assert proc.returncode == 0
    assert proc.stdout == (
        "ADVISORY src-without-test: 5 source file(s) changed, no test file changed "
        "(src/a.py, src/b.py, src/c.py, +2 more). Add or update a test, or ignore if the "
        "change is behavior-neutral.\n")


def test_src_plus_test_is_silent(repo):
    base = _base(repo)
    c1 = commit(repo, {"src/app.py": "x = 1\n", "tests/test_app.py": "def test_a(): pass\n"})
    proc = run_script(repo, "--range", "%s..%s" % (base, c1))
    assert proc.returncode == 0
    assert proc.stdout == ""


SILENT_SETS = (
    ("docs-only", {"README.md": "y\n", "docs/x.md": "z\n"}, ()),
    ("data-only", {"a.json": "{}\n", "b.yaml": "a: 1\n"}, ()),
    ("shell-only", {"run.sh": "echo\n"}, ()),
    ("deleted-source", {}, ("src/old.py",)),
)


@pytest.mark.parametrize("name,files,delete", SILENT_SETS, ids=[s[0] for s in SILENT_SETS])
def test_silent_sets(tmp_path, name, files, delete):
    repo = make_repo(tmp_path / "r")
    if delete:
        commit(repo, {"src/old.py": "x = 1\n"}, "add old")
    base = _base(repo)
    c1 = commit(repo, files, "set", delete=delete)
    quiet = run_script(repo, "--range", "%s..%s" % (base, c1))
    assert quiet.returncode == 0
    assert quiet.stdout == ""
    c2 = commit(repo, {"src/ctl.py": "x = 1\n"}, "control")
    loud = run_script(repo, "--range", "%s..%s" % (base, c2))
    assert "src-without-test" in loud.stdout
    assert "ctl.py" in loud.stdout
