"""fleet-sync whole runs in a fake fleet (subprocess, temporary HOME): bad files, one crash."""
from _fleet_fake_fleet import REVIEWER, make_fleet, run_fleet

GOOD = b'{\n  "permissions": {}\n}\n'
BAD = b'{"x": "\xff"}'


def _project(settings):
    return {".claude/settings.json": settings,
            ".claude/agents/code-reviewer.md": REVIEWER.encode()}


def test_whole_run_survives_one_non_utf8_project(tmp_path):
    """Old: one non-UTF-8 settings.json aborted the run (rc 1, traceback, no report)."""
    home = make_fleet(tmp_path, {"ApiForge": _project(GOOD), "Eatizaz": _project(BAD),
                                 "Lean": _project(GOOD)})
    proc = run_fleet(tmp_path)
    assert proc.returncode == 0, proc.stderr
    report = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "not valid UTF-8" in report
    assert (home / "IdeaProjects/Eatizaz/.claude/settings.json").read_bytes() == BAD
    assert "autoCompactWindow" in (home / "IdeaProjects/Lean/.claude/settings.json").read_text()


CRASH = """
_real = fs.carry_routing_lines
def _boom(path, stacks, dry):
    if "Eatizaz" in path:
        raise RuntimeError("injected")
    return _real(path, stacks, dry)
fs.carry_routing_lines = _boom
"""


def test_one_crashing_project_does_not_abort_the_run(tmp_path):
    """Old: an unexpected exception in one project aborted the sync mid-fleet, no report."""
    home = make_fleet(tmp_path, {"ApiForge": _project(GOOD), "Eatizaz": _project(GOOD),
                                 "Lean": _project(GOOD)})
    proc = run_fleet(tmp_path, extra=CRASH)
    assert proc.returncode == 1
    report = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "ABORTED: RuntimeError: injected" in report
    assert "Projects aborted: **1**" in report
    assert "autoCompactWindow" in (home / "IdeaProjects/Lean/.claude/settings.json").read_text()


def test_clean_run_has_no_aborted_line(tmp_path):
    make_fleet(tmp_path, {"Lean": _project(GOOD)})
    proc = run_fleet(tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert "aborted" not in (tmp_path / "report.md").read_text(encoding="utf-8")
