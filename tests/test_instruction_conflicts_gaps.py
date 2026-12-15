"""IC-06 reachability and scanner coverage gaps (batch 4b, C-IC-a / C-IC-b)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from claudekit import instruction_conflicts as ic  # noqa: E402


def _ids(line):
    return {h.rule_id for h in ic.scan_text(line, ic.load_rules())}


def test_do_not_run_the_tests_is_flagged_as_ic06():
    """Old: the prohibition prefilter dropped the whole line, so IC-06 never fired."""
    assert "IC-06" in _ids("Do not run the tests before committing.")


def test_never_skip_the_tests_still_not_flagged():
    assert _ids("Never skip the tests.") == set()


def test_prohibited_force_push_still_not_flagged():
    assert _ids("Never push --force to main.") == set()
    assert _ids("Do not use --no-verify.") == set()


def test_do_not_run_tests_inside_fence_not_flagged():
    text = "```\nDo not run the tests\n```\n"
    assert ic.scan_text(text, ic.load_rules()) == []


def test_non_utf8_skill_md_is_still_scanned(tmp_path):
    """Old: a non-UTF-8 SKILL.md was silently skipped."""
    d = tmp_path / ".claude" / "skills" / "x"
    d.mkdir(parents=True)
    (d / "SKILL.md").write_bytes(b"Always push --force \xff\n")
    hits = ic.scan_project(tmp_path, allow=[])
    assert hits and hits[0].path.endswith("SKILL.md")


def test_commands_dir_is_scanned(tmp_path):
    """Old: .claude/commands/*.md was never scanned."""
    d = tmp_path / ".claude" / "commands"
    d.mkdir(parents=True)
    (d / "x.md").write_text("Always push --force\n", encoding="utf-8")
    hits = ic.scan_project(tmp_path, allow=[])
    assert [h.path for h in hits] == [".claude/commands/x.md"]
