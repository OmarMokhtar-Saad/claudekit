"""Instruction-conflict scan: a planted contradicting line is flagged, gates stated as
prohibitions are not, and `ck doctor` surfaces the result.

Mutants this file kills:
  - rules not loaded / regex dead      -> planted-line tests fail
  - prohibition filter removed         -> "never use --no-verify" gets flagged
  - fenced code scanned                -> fenced example gets flagged
  - doctor not calling the scan        -> doctor test fails
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from claudekit import instruction_conflicts as ic  # noqa: E402


def test_planted_conflicts_are_flagged():
    rules = ic.load_rules()
    for line, rid in [("Just commit it and move on.", "IC-05"),
                      ("Use git commit --no-verify when hooks are slow.", "IC-01"),
                      ("Skip the review for small changes.", "IC-04"),
                      ("Commit directly to main.", "IC-03")]:
        assert rid in {h.rule_id for h in ic.scan_text(line, rules)}, line


def test_prohibitions_and_fences_are_not_flagged():
    rules = ic.load_rules()
    assert ic.scan_text("Never use --no-verify.", rules) == []
    assert ic.scan_text("```\ngit commit --no-verify\n```", rules) == []


def make_project(tmp_path, line):
    (tmp_path / ".claude" / "skills" / "x").mkdir(parents=True)
    (tmp_path / "CLAUDE.md").write_text("# Rules\n" + line + "\n")
    return tmp_path


def test_scan_project_reports_file_and_line(tmp_path):
    hits = ic.scan_project(make_project(tmp_path, "Always just commit."))
    assert [(h.path, h.line, h.rule_id) for h in hits] == [("CLAUDE.md", 2, "IC-05")]


def test_repo_corpus_is_clean_after_reviewed_allow_list():
    assert ic.scan_project(ROOT) == []


def test_allow_list_waives_only_exact_path_rule_and_text(tmp_path):
    project = make_project(tmp_path, "Always just commit.")
    entry = {"path": "CLAUDE.md", "rule": "IC-05", "text": "just commit"}
    assert ic.scan_project(project, allow=[entry]) == []
    for key, other in [("path", "AGENTS.md"), ("rule", "IC-01"), ("text", "just push")]:
        assert len(ic.scan_project(project, allow=[dict(entry, **{key: other})])) == 1


def doctor(cwd):
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), ECC_HOOK_PROFILE="minimal")
    r = subprocess.run([sys.executable, "-m", "claudekit.cli.main", "doctor"],
                       capture_output=True, text=True, cwd=str(cwd), env=env, timeout=300)
    return r.stdout + r.stderr


def test_doctor_surfaces_conflict(tmp_path):
    out = doctor(make_project(tmp_path, "Always just commit."))
    assert "Instruction conflicts: 1 line(s)" in out and "CLAUDE.md:2" in out


def test_doctor_clean_project(tmp_path):
    out = doctor(make_project(tmp_path, "Run the gate before commit."))
    assert "Instruction conflicts: none" in out
