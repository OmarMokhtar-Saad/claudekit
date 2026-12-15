"""ck doctor: every counted config.json warning has a checks[] row."""
import json

import pytest
from test_doctor_json import BASH, ck, install

pytestmark = pytest.mark.skipif(BASH is None, reason="needs bash")


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    proj = install(tmp_path_factory.mktemp("warn"), "--full")
    cfg = proj / ".claude" / "hooks" / "config.json"
    data = json.loads(cfg.read_text(encoding="utf-8"))
    data.setdefault("project", {}).update(build_cmd="", test_cmd="", lint_cmd="")
    cfg.write_text(json.dumps(data), encoding="utf-8")
    return proj


def test_every_counted_warning_has_a_checks_row(project):
    """Old behaviour: summary.warned counted the 3 config.json warnings but checks[] held
    only 1 warn, so a --strict --json failure had no listed cause."""
    report = json.loads(ck("doctor", "--json", cwd=project).stdout)
    checks, summary = report["checks"], report["summary"]
    assert sum(1 for c in checks if c["status"] == "warn") == summary["warned"]
    skips = sum(1 for c in checks if c["status"] == "skip")
    assert len(checks) == summary["applicable"] + skips
    named = {c["name"]: c for c in checks if "not configured" in c["name"]}
    for cmd in ("build_cmd", "test_cmd", "lint_cmd"):
        row = named[f"config.json: {cmd} not configured"]
        assert row["fix_next"]
    assert len({c["id"] for c in checks}) == len(checks)


def test_human_log_keeps_the_config_json_warning_lines(project):
    out = ck("doctor", cwd=project).stdout
    assert "config.json: build_cmd not configured" in out
