"""Mutation proof as real tests: a mutated copy of src-no-test.py must produce wrong output."""

import shutil

from src_no_test_helpers import (
    RISK,
    SCRIPT,
    commit,
    git,
    load_script,
    make_repo,
    run_script,
    table_failures,
)


def _mutant(tmp_path, anchor, replacement):
    text = SCRIPT.read_text()
    assert text.count(anchor) == 1, "anchor drifted: %r" % anchor
    mut = tmp_path / "mut"
    mut.mkdir()
    (mut / "src-no-test.py").write_text(text.replace(anchor, replacement))
    shutil.copy(str(RISK), str(mut / "review-risk.py"))
    shutil.copy(str(RISK.with_name("review_risk_input.py")), str(mut / "review_risk_input.py"))
    return mut / "src-no-test.py"


def _range(repo, files):
    base = git(repo, "rev-parse", "HEAD")
    return "%s..%s" % (base, commit(repo, files))


def test_m1_test_file_guard(tmp_path):
    repo = make_repo(tmp_path / "r")
    rng = _range(repo, {"src/app.py": "x = 1\n", "tests/test_app.py": "def test_a(): pass\n"})
    mutant = _mutant(tmp_path, "or any(is_test_path(p) for p in paths)", "or False")
    assert run_script(repo, "--range", rng).stdout == ""
    assert "src-without-test" in run_script(repo, "--range", rng, script=mutant).stdout


def test_m2_detector(tmp_path):
    repo = make_repo(tmp_path / "r")
    rng = _range(repo, {"src/app.py": "x = 1\n", "pkg/foo_test.go": "package p\n"})
    anchor = "def is_test_path(path):\n"
    mutant = _mutant(tmp_path, anchor, anchor + "    return False\n")
    assert table_failures(load_script(SCRIPT)) == []
    assert "pkg/foo_test.go" in table_failures(load_script(mutant))
    assert run_script(repo, "--range", rng).stdout == ""
    assert "src-without-test" in run_script(repo, "--range", rng, script=mutant).stdout


def test_m3_dead_advisory(tmp_path):
    repo = make_repo(tmp_path / "r")
    rng = _range(repo, {"src/app.py": "x = 1\n"})
    anchor = "def advise(files, rv):\n"
    mutant = _mutant(tmp_path, anchor, anchor + "    return None\n")
    assert "src-without-test" in run_script(repo, "--range", rng).stdout
    assert run_script(repo, "--range", rng, script=mutant).stdout == ""
