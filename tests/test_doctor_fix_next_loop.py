"""ck doctor: fix_next for a broken install file names a command that really helps."""
import json
import shlex
import subprocess
import sys

import pytest
from test_doctor_json import BASH, ROOT, _env, ck, install

pytestmark = pytest.mark.skipif(BASH is None, reason="needs bash")


@pytest.fixture
def project(tmp_path):
    return install(tmp_path, "--full")


def _check(project, name):
    report = json.loads(ck("doctor", "--json", cwd=project).stdout)
    return next(c for c in report["checks"] if c["name"].startswith(name))


def _run_fix(project, fix_next, cwd):
    assert fix_next.startswith("ck update")
    cmd = [sys.executable, "-m", "claudekit.cli.main", *shlex.split(fix_next)[1:],
           str(project), "--yes"]
    env = dict(_env(), CLAUDEKIT_HOME=str(ROOT))
    return subprocess.run(cmd, capture_output=True, text=True, cwd=str(cwd), env=env,
                          timeout=300)


def _fix_loop(project, rel, name):
    (project / ".claude" / rel).write_text("{bad", encoding="utf-8")
    row = _check(project, name)
    assert row["status"] == "fail"
    assert row["fix_next"] != "ck update"
    assert _run_fix(project, row["fix_next"], project).returncode == 0
    assert _check(project, name)["status"] != "fail"


def test_fix_next_for_broken_config_json_actually_repairs_it(project):
    """Old behaviour: fix_next was `ck update`, which kept the modified file (rc 0) and
    left the check failing."""
    _fix_loop(project, "hooks/config.json", "Hooks config.json")


def test_profile_json_failure_fix_next_repairs_it(project):
    """Old behaviour: fix_next was `ck update`, which kept the empty profile.json."""
    (project / ".claude" / "profiles" / "strict" / "profile.json").write_text("")
    row = _check(project, "Profile declarations")
    assert row["status"] == "fail" and row["fix_next"] != "ck update"
    assert _run_fix(project, row["fix_next"], project).returncode == 0
    assert _check(project, "Profile declarations")["status"] != "fail"


def test_fix_next_for_invalid_settings_json_is_not_ck_update(project, tmp_path):
    """Old behaviour: `ck update` -> rc 1 "Installation failed"."""
    settings = project / ".claude" / "settings.json"
    settings.write_text("{bad", encoding="utf-8")
    row = _check(project, "settings.json")
    assert row["status"] == "fail"
    assert row["fix_next"].startswith("python3 -m json.tool ")
    assert str(settings.resolve()) in row["fix_next"]
    run = subprocess.run(shlex.split(row["fix_next"]), capture_output=True, text=True,
                         cwd=str(tmp_path))
    assert run.returncode != 0 and "Expecting" in run.stdout + run.stderr


def test_wrong_typed_settings_json_has_no_misleading_fix_cmd(project, tmp_path):
    """Old behaviour: fix_next was `ck update`, which refuses to touch settings.json."""
    settings = project / ".claude" / "settings.json"
    settings.write_text("[]", encoding="utf-8")
    row = _check(project, "settings.json")
    assert row["status"] == "fail" and "expected an object" in row["detail"]
    assert row["fix_next"].startswith("python3 -c ")
    assert str(settings.resolve()) in row["fix_next"]
    assert "json.tool" not in row["fix_next"]
    run = subprocess.run(shlex.split(row["fix_next"]), capture_output=True, text=True,
                         cwd=str(tmp_path))
    assert run.returncode == 1 and "top level: list" in run.stdout
