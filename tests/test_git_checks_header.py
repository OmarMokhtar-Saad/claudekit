"""B-F10: the `git_checks.py` header must not claim the file is loaded on its own."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
GIT_CHECKS = REPO / "src" / "claudekit" / "security" / "git_checks.py"
VENDOR = REPO / ".claude" / "operations" / "scripts" / "vendor_security.py"


def test_header_does_not_claim_the_file_loads_alone():
    """Old text said the gates "load this file on its own" (false since the validator split)."""
    assert "load this file on its own" not in GIT_CHECKS.read_text()


def test_vendored_copy_ships_the_sibling_modules(tmp_path):
    """Guard for the fact the new comment relies on (green before and after)."""
    dest = tmp_path / "hooks"
    dest.mkdir()
    subprocess.run([sys.executable, str(VENDOR), str(dest)], check=True, capture_output=True)
    pkg = dest / "vendor" / "claudekit_security"
    assert (pkg / "git_checks.py").is_file()
    assert (pkg / "command_rules.py").is_file()
