"""The generated, gitignored plan index must not be tracked."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
INDEX = ".claude/plans/INDEX.md"

pytestmark = pytest.mark.skipif(
    shutil.which("git") is None or not (ROOT / ".git").exists(), reason="needs a git checkout")


def _git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


def test_gitignored_plan_index_is_not_tracked():
    """Old behaviour: .claude/plans/INDEX.md was tracked although .gitignore ignores it,
    so gen-plan-index.py dirtied a tracked file."""
    assert _git("ls-files", "--", INDEX).stdout.strip() == ""
    assert _git("check-ignore", "-q", INDEX).returncode == 0
