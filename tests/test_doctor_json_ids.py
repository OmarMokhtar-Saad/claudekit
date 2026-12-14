"""doctor --json: jsonschema warning fix_next, stable check ids, uniform error schema."""
import sys

import pytest
from test_doctor_json import BASH, ROOT, ck, doctor_report, install, main

PIP = "pip install 'claudekit-agents[validation]'"


def _schema_fix(monkeypatch, tmp_path, with_schema):
    if with_schema:
        (tmp_path / "config.schema.json").write_text("{}")
    monkeypatch.setattr(main, "find_claudekit_root", lambda: tmp_path)
    monkeypatch.setitem(sys.modules, "jsonschema", None)
    seen = []

    def check(name, condition, fix_hint="", fix_cmd=None):
        seen.append((name, condition, fix_cmd))

    main._check_config_schema({}, check)
    name, cond, cmd = seen[0]
    assert cond == "warn"
    return doctor_report.fix_next_for(name, "warn", cmd)


def test_jsonschema_warning_fix_next_is_the_pip_extra(monkeypatch, tmp_path):
    assert _schema_fix(monkeypatch, tmp_path, True) == PIP


def test_missing_schema_warning_still_says_ck_update(monkeypatch, tmp_path):
    assert _schema_fix(monkeypatch, tmp_path, False) == "ck update"


def test_id_is_stable_across_dynamic_text():
    cid = doctor_report.check_id
    assert cid("Python 3.14.7") == cid("Python 3.8.1") != ""
    assert cid("Commands installed: 3") == cid("Commands installed: 4")
    assert cid("Hook: a.py") == cid("Hook: a.py (executable)")
    assert cid("Hook: a.py") != cid("Hook: b.py")


def test_error_report_has_the_report_schema():
    full = doctor_report.build_report([], {}, "/r", "1", False, None, 1, "v", [])
    assert set(doctor_report.error_report("x")) >= set(full)
    assert doctor_report.error_report("x")["error"] == "x"


@pytest.mark.skipif(BASH is None, reason="bash required")
def test_ids_unique_on_fresh_minimal_install(tmp_path):
    import json
    target = install(tmp_path)
    r = ck("doctor", "--json", str(target), cwd=tmp_path)
    checks = json.loads(r.stdout)["checks"]
    assert checks and all(c["id"] for c in checks)
    ids = [c["id"] for c in checks]
    assert len(set(ids)) == len(ids), sorted(i for i in ids if ids.count(i) > 1)
    assert ROOT.exists()
