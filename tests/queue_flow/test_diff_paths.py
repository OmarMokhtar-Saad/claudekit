from __future__ import annotations

import pytest

from claudekit.queue import eligibility as el
from claudekit.queue.dispatch_ports import subprocess_run
from claudekit.queue.staging_git import parse_numstat
from tests.queue_flow.helpers.gitfix import GitFix


@pytest.fixture
def fix(tmp_path):
    return GitFix(tmp_path)


def diff_of(fix, n, run=subprocess_run):
    git = fix.staging(run)
    base = git.fetch_trunk("main")
    return git.diff(base, git.fetch_pr(n))


def test_diff_argv_forms(fix):
    fix.make_pr(1, {"src/b.py": "b\n"})
    calls = []

    def spy(argv, cwd, timeout, env, stdin):
        calls.append(list(argv))
        return subprocess_run(argv, cwd, timeout, env, stdin)

    diff_of(fix, 1, spy)
    diffs = [a for a in calls if a[1] == "diff"]
    assert [d[3:] for d in diffs[:2]] == [["--name-only", "-z", "--no-renames"],
                                         ["--numstat", "-z", "--no-renames"]]
    assert all("..." in d[2] for d in diffs)


def test_rename_out_of_hooks_lists_both_paths(fix):
    fix.advance_trunk({".claude/hooks/x.sh": "echo\n"})
    fix.base0 = fix.trunk_sha()
    fix.git("checkout", "-q", "--detach", fix.base0, cwd=fix.clone)
    fix.git("mv", ".claude/hooks/x.sh", "src/x.sh", cwd=fix.clone)
    fix.git("-c", "user.name=t", "-c", "user.email=t@l", "commit", "-q", "-m", "mv", cwd=fix.clone)
    fix.git("push", "-q", "origin", "HEAD:refs/pull/2/head", cwd=fix.clone)
    fix.git("checkout", "-q", "main", cwd=fix.clone)
    info = diff_of(fix, 2)
    assert ".claude/hooks/x.sh" in info.paths and "src/x.sh" in info.paths
    assert any(el.is_protected(p) for p in info.paths)


def test_case_variant_path_is_protected(fix):
    fix.make_pr(1, {".Claude/Hooks/x": "x\n"})
    assert any(el.is_protected(p) for p in diff_of(fix, 1).paths)


def test_three_dot_ignores_trunk_only_protected_change(fix):
    fix.make_pr(1, {"src/a.py": "a = 2\n"})
    fix.advance_trunk({".claude/hooks/y.sh": "y\n"})
    info = diff_of(fix, 1)
    assert info.paths == ("src/a.py",)
    assert not any(el.is_protected(p) for p in info.paths)


def test_nfd_spelling_matches():
    assert el.is_protected("decisions/e\u0301.md")
    assert el.is_protected(".ai/decisions/\u0041\u030a.md")


def test_names_with_spaces_and_newlines_split_by_nul(fix):
    fix.make_pr(1, {"a b.txt": "x\n", "line\nbreak.txt": "y\n"})
    info = diff_of(fix, 1)
    assert set(info.paths) == {"a b.txt", "line\nbreak.txt"} and info.files == 2


def test_numstat_binary_and_counts():
    assert parse_numstat("3\t1\tsrc/a.py\0-\t-\tx.bin\0") == (2, 4, 1)
    assert parse_numstat("") == (0, 0, 0)
