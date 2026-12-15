"""review-risk classify --plan: a bare `Files:` line reads the bullets under it (audit C-N3)."""

from _review_risk_helpers import rr


def _plan(tmp_path, body):
    plan = tmp_path / "plan.md"
    plan.write_text("# Plan\n\n" + body)
    return plan


def _classify(tmp_path, body):
    return rr(tmp_path, ["classify", "--plan", str(_plan(tmp_path, body))])


def test_bare_files_line_with_backticked_bullets(tmp_path):
    """Old: bare `Files:` gave no items, so `RISK: low (no risk signals)` rc 0."""
    proc = _classify(tmp_path, "Files:\n- `.claude/hooks/x.sh`\n- `tests/test_x.py`\n")
    assert proc.returncode == 0
    assert "RISK: medium" in proc.stdout and "sensitive-path" in proc.stdout


def test_bare_files_line_with_new_suffix_and_delete(tmp_path):
    """Old: low (no risk signals); `(NEW)` is dropped and `(delete)` is kept as a delete."""
    proc = _classify(tmp_path, "Files:\n- src/a.py (NEW)\n- tests/test_a.py (NEW)\n"
                     "- src/old.py (delete)\n\nMore text\n")
    assert "delete" in proc.stdout and "RISK: high" in proc.stdout


def test_new_suffix_is_stripped_before_path_matching(tmp_path):
    """Kept `(NEW)` made `install.sh (NEW)` miss the hard-path match."""
    proc = _classify(tmp_path, "Files:\n- install.sh (NEW)\n")
    assert "hard-path" in proc.stdout


def test_bare_files_line_with_indented_comma_continuation(tmp_path):
    """Old: low (no risk signals) for the indented comma-separated shape."""
    proc = _classify(tmp_path, "Files:\n    `install.sh`, `tests/test_x.py`,\n"
                     "    `tests/test_y.py`\n\n## Next\n")
    assert "hard-path" in proc.stdout and "RISK: high" in proc.stdout


def test_bullets_stop_at_heading(tmp_path):
    """Entries after the list (a heading and later bullets) are not read."""
    proc = _classify(tmp_path, "Files:\n- README.md\n## Notes\n- install.sh\n")
    assert "RISK: low" in proc.stdout


def test_empty_files_list_exits_2(tmp_path):
    """Old: a bare `Files:` with nothing under it printed low and exited 0."""
    proc = _classify(tmp_path, "Files:\n\n## Next\n- install.sh\n")
    assert proc.returncode == 2
    assert "empty Files: list" in proc.stderr


def test_inline_files_line_still_works(tmp_path):
    proc = _classify(tmp_path, "Files: install.sh, tests/test_x.py (delete)\n")
    assert proc.returncode == 0 and "hard-path" in proc.stdout
