"""review-risk read_range with -z: quoted non-ASCII paths and rename pairs (audit D-D12)."""

import os

import pytest
from _review_risk_helpers import read_range_in, rr, src_no_test
from src_no_test_helpers import commit, git, make_repo

RNG = "HEAD~1..HEAD"


def _rename(repo, old, new):
    (repo / new).parent.mkdir(parents=True, exist_ok=True)
    git(repo, "mv", old, new)
    commit(repo, {})


def test_non_ascii_doc_path_is_not_git_quoted(tmp_path):
    """Old: `docs/é.md` read as a quoted octal path, a docs-only change rated medium."""
    repo = make_repo(tmp_path / "r")
    commit(repo, {"docs/é.md": "x\n"})
    files, _ = read_range_in(repo, RNG)
    assert files == [("docs/é.md", False)]
    assert "RISK: low" in rr(repo, ["classify", "--range", RNG]).stdout


def test_src_no_test_sees_non_ascii_source(tmp_path):
    """Old: `src/café.py` committed, src-no-test --range stayed silent."""
    repo = make_repo(tmp_path / "r")
    commit(repo, {"src/café.py": "x = 1\n"})
    out = src_no_test(repo, ["--range", RNG]).stdout
    assert "ADVISORY src-without-test: 1 source file(s)" in out and "café" in out


def test_rename_into_hard_path_scores_old_path(tmp_path):
    """Old: `git mv install.sh setup2.sh` rated medium (no-tests); the old path was dropped."""
    repo = make_repo(tmp_path / "r")
    commit(repo, {"install.sh": "echo hi\n"})
    _rename(repo, "install.sh", "setup2.sh")
    out = rr(repo, ["classify", "--range", RNG]).stdout
    assert "RISK: high" in out and "hard-path" in out


def test_rename_out_of_hooks_keeps_sensitive_signal(tmp_path):
    """Old: `.claude/hooks/h.sh -> tests/h.sh` rated low (no risk signals)."""
    repo = make_repo(tmp_path / "r")
    commit(repo, {".claude/hooks/h.sh": "echo hi\n"})
    _rename(repo, ".claude/hooks/h.sh", "tests/h.sh")
    assert "sensitive-path" in rr(repo, ["classify", "--range", RNG]).stdout


def test_plain_rename_is_not_a_delete(tmp_path):
    """Pins both paths without a delete flag (a --no-renames fix would force high)."""
    repo = make_repo(tmp_path / "r")
    commit(repo, {"src/a.py": "x = 1\n"})
    _rename(repo, "src/a.py", "src/b.py")
    out = rr(repo, ["classify", "--range", RNG]).stdout
    assert "delete" not in out and "RISK: medium" in out


def test_src_no_test_counts_both_rename_paths(tmp_path):
    """Both rename paths are shown: a one-file rename reports 2 source file(s)."""
    repo = make_repo(tmp_path / "r")
    commit(repo, {"src/a.py": "x = 1\n"})
    _rename(repo, "src/a.py", "src/b.py")
    assert "2 source file(s)" in src_no_test(repo, ["--range", RNG]).stdout


def test_non_utf8_path_does_not_raise(tmp_path):
    """A raw 0xff filename must not crash the reader."""
    repo = make_repo(tmp_path / "r")
    try:
        with open(os.fsencode(str(repo)) + b"/g\xff.txt", "w") as fh:
            fh.write("x")
    except OSError:
        pytest.skip("filesystem refuses non-UTF-8 names")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "raw")
    assert rr(repo, ["classify", "--range", RNG]).returncode == 0
