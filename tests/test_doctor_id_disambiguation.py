"""doctor_report: colliding check ids get a distinct, stable hash suffix."""
from claudekit.cli import doctor_report


def _ids(*names):
    records = [{"name": n, "condition": True, "detail": "", "fix_cmd": None} for n in names]
    report = doctor_report.build_report(records, {}, "/r", "1", False, None, 0, "v", [])
    return [c["id"] for c in report["checks"]]


def test_colliding_check_ids_get_distinct_stable_suffixes():
    """Old behaviour: no test covered the suffix; removing it left every collision as
    duplicate ids."""
    run1 = _ids("Hook helper: foo (3 invoked)", "Hook helper: bar (3 invoked)")
    assert run1 == ["hook-helper-e55c8816", "hook-helper-18eeef77"]
    run2 = _ids("Hook helper: foo (4 invoked)", "Hook helper: bar (3 invoked)")
    assert run2[0] == "hook-helper-e55c8816"
    run3 = _ids("config.json: build_cmd not configured",
                "config.json: test_cmd not configured")
    assert run3 == ["config-json-9a64770d", "config-json-da2f736d"]


def test_unique_ids_are_left_unsuffixed():
    ids = _ids("Hook helper: foo", "Commands installed: 3")
    assert ids == [doctor_report.check_id("Hook helper: foo"),
                   doctor_report.check_id("Commands installed: 3")]
