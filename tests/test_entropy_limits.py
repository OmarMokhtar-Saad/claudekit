"""Documented limits of the entropy scan, pinned (audit B-E2..B-E5).

Each test passes on current source. Fixing any of them changes the default advisory output, which
is an owner decision, so a change must flip a pin on purpose.
"""
import random
import string
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _entropy_hook_helpers import REPO, random_value  # noqa: E402

sys.path.insert(0, str(REPO / "src"))
from claudekit.security.entropy import load_allow_paths, scan_diff, scan_text  # noqa: E402

VALUE = random_value()


def _diff(path_header, body):
    return (f"diff --git a/x b/x\n--- a/x\n+++ {path_header}\n@@ -0,0 +1,1 @@\n+{body}\n")


# Key name split so this file does not itself match the repo self-scan
# (tests/test_day_one_blockers.py::test_no_committed_file_matches_a_live_pattern).
_KEY = "pass" + "word"


def _assign(value):
    return f'{_KEY} = "{value}"'


def test_long_line_is_skipped():
    """Documented limit, pinned; see audit B-E2: lines over 2000 chars are not scanned."""
    tail = f'"apiKey":"{VALUE}"'
    assert len(scan_text(tail, "a.json")) == 1
    assert scan_text("x" * 2100 + tail, "a.json") == []


def test_allow_dir_entry_is_not_a_prefix():
    """Documented limit, pinned; see audit B-E3: `src/` does not suppress `src/a.py`."""
    diff = _diff("b/src/a.py", f"client_secret: {VALUE}")
    assert len(scan_diff(diff, ["src/"])) == 1
    assert scan_diff(diff, ["*.py"]) == []  # fnmatch `*` crosses directories


def test_gitleaksignore_four_field_line_reads_commit_as_path(tmp_path):
    """Documented limit, pinned; see audit B-E3: `<commit>:<path>:<rule>:<line>` gives path=commit."""
    (tmp_path / ".gitleaksignore").write_text("abc123:src/a.py:generic-api-key:3\n")
    (tmp_path / ".entropy-allow").write_text("docs/*\n")
    assert load_allow_paths(tmp_path) == ["abc123", "docs/*"]


def test_git_quoted_path_is_scanned_and_stays_quoted():
    """Documented limit, pinned; see audit B-E4: a quoted path keeps its quotes."""
    found = scan_diff(_diff('"b/\\303\\251.png"', f"client_secret: {VALUE}"))
    assert [f.path for f in found] == ['"b/\\303\\251.png"']  # .png skip does not see the quote
    assert len(scan_diff(_diff('"b/\\303\\251.py"', f"client_secret: {VALUE}"), ["é.py"])) == 1


def test_secrets_the_assignment_regex_does_not_see():
    """Documented limit, pinned; see audit B-E5: charset, length and alphabet limits."""
    rng = random.Random(7)
    letters = "".join(rng.choice(string.ascii_letters) for _ in range(30))
    long_value = "A1" + "".join(rng.choice(string.ascii_letters + string.digits) for _ in range(298))
    assert len(scan_text(_assign(VALUE), "a.py")) == 1  # control: the same shape is seen
    assert scan_text(_assign("Xk9$mQ2vB7!tL4pR8wY3nH1"), "a.py") == []
    assert scan_text(_assign(long_value), "a.py") == []
    assert scan_text(_assign(letters), "a.py") == []
