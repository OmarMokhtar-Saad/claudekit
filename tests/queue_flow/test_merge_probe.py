"""``GitStaging.merge_check`` against real git: clean, proven conflict, unknown."""
from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional, Tuple

import pytest

from claudekit.queue.staging_git import GitStaging
from tests.queue_flow.helpers.gitfix import GitFix


@pytest.fixture
def fix(tmp_path: Path) -> GitFix:
    return GitFix(tmp_path)


def _fetched(fix: GitFix, files: Dict[str, str],
             trunk: Optional[Dict[str, str]] = None) -> Tuple[GitStaging, str, str]:
    fix.make_pr(1, files)
    if trunk:
        fix.advance_trunk(trunk)
    git = fix.staging()
    return git, git.fetch_trunk("main"), git.fetch_pr(1)


def test_clean_pr_merges(fix: GitFix) -> None:
    git, base, head = _fetched(fix, {"src/b.py": "b = 2\n"})
    assert git.merge_check(base, head) is True


def test_pr_conflicting_with_advanced_trunk(fix: GitFix) -> None:
    git, base, head = _fetched(fix, {"shared.txt": "one\nPR\nthree\n"},
                               {"shared.txt": "one\nTRUNK\nthree\n"})
    assert git.merge_check(base, head) is False


def test_unknown_or_malformed_sha_is_unknown(fix: GitFix) -> None:
    git, base, _head = _fetched(fix, {"src/b.py": "b = 2\n"})
    assert git.merge_check(base, "f" * 40) is None
    assert git.merge_check("main", "--help") is None
