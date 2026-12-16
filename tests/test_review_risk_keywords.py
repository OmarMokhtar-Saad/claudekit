"""C-N6: the keywords signal counts added lines of non-docs paths only."""
import os

from _review_risk_helpers import load_input, read_range_in, rr
from src_no_test_helpers import _env, commit, git, make_repo

RNG = "HEAD~1..HEAD"


def _out(repo):
    return rr(repo, ["classify", "--range", RNG]).stdout


def test_prose_in_markdown_is_not_a_keyword_hit(tmp_path):
    """Old: RISK: medium (keywords) for a README that only says 'token'."""
    repo = make_repo(tmp_path / "r")
    commit(repo, {"README.md": "the token budget is 5\n"})
    out = _out(repo)
    assert "RISK: low" in out and "keywords" not in out


def test_keyword_in_source_still_fires(tmp_path):
    repo = make_repo(tmp_path / "r")
    commit(repo, {"src/a.py": "os.chmod(p, 0o777)\n", "tests/test_a.py": "x = 1\n"})
    out = _out(repo)
    assert "keywords" in out and "RISK: medium" in out


def test_mixed_commit_counts_only_non_doc_lines(tmp_path):
    repo = make_repo(tmp_path / "r")
    commit(repo, {"README.md": "secret\n", "src/a.py": "x = 1\n", "tests/test_a.py": "x = 1\n"})
    assert "keywords" not in _out(repo)
    commit(repo, {"README.md": "secret\nmore\n", "src/a.py": "secret = 1\n"})
    assert "keywords" in _out(repo)


def test_non_ascii_paths(tmp_path):
    repo = make_repo(tmp_path / "r")
    commit(repo, {"docs/é.md": "token\n"})
    assert "keywords" not in _out(repo)
    commit(repo, {"src/café.py": "token = 1\n", "tests/test_a.py": "x = 1\n"})
    assert "keywords" in _out(repo)


def test_rename_without_edit_adds_no_keyword_lines(tmp_path):
    repo = make_repo(tmp_path / "r")
    commit(repo, {"src/a.py": "token = 1\n", "tests/test_a.py": "x = 1\n"})
    git(repo, "mv", "src/a.py", "src/b.py")
    commit(repo, {})
    assert "keywords" not in _out(repo)


def test_read_range_returns_no_doc_lines(tmp_path):
    repo = make_repo(tmp_path / "r")
    commit(repo, {"README.md": "the token budget is 5\n"})
    _, added = read_range_in(repo, RNG)
    assert added == []


def test_read_range_from_subdirectory(tmp_path):
    """A plain `:(literal)` pathspec resolves against cwd and would return []."""
    repo = make_repo(tmp_path / "r")
    commit(repo, {"src/a.py": "token = 1\n", "tests/test_a.py": "x = 1\n"})
    old_cwd, old_env = os.getcwd(), dict(os.environ)
    os.environ.update(_env(repo))
    os.chdir(str(repo / "src"))
    try:
        _, added = load_input().read_range(RNG)
    finally:
        os.chdir(old_cwd)
        os.environ.clear()
        os.environ.update(old_env)
    assert "token = 1" in added


def test_agent_prompt_markdown_keyword_does_not_raise_level(tmp_path):
    """Old: RISK: high. Pins the owner-accepted option A trade-off."""
    repo = make_repo(tmp_path / "r")
    commit(repo, {".claude/agents/x.md": "allowedTools\n"})
    out = _out(repo)
    assert "sensitive-path" in out and "keywords" not in out and "RISK: medium" in out
