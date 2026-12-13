"""Pre-registration module + lock/verify CLI (offline; a stub binary stands in for claude)."""
import copy
import importlib.util
import json
import os

os.environ["ECC_HOOK_PROFILE"] = "minimal"

from prereg_helpers import ROOT, SPEC, Lab, assert_no_real_claude  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "evalprereg_under_test", ROOT / "scripts" / "evalprereg.py")
ep = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ep)

NOW = "2026-06-01T00:00:00Z"
LOCKED = "2026-05-01T00:00:00Z"


def _st(model, pow_k, eid="e1", at_k=1.0):
    return {"eval": eid, "model": model, "trials": 4, "passes": 2, "k": 2,
            "pass_at_k": at_k, "pass_pow_k": pow_k, "flaky": False,
            "results": [{"status": "pass", "duration_s": 1.0}]}


def _record(**over):
    spec = dict(SPEC, eval_ids=["e1"], sample_size=4, **over)
    return ep.build_record(spec, {"e1": "sha256:aa"}, LOCKED)


def _run(record, stats, trials=4, digests=None):
    return {"digests_now": digests or {"e1": "sha256:aa"}, "stats": stats,
            "total_cost": 0.1, "trials": trials, "started_at": NOW}


def _report(record, stats):
    block = ep.evaluate_run(record, _run(record, stats))
    return {"evals": stats, "prereg": block}


def test_lock_writes_hashed_record_and_never_overwrites(tmp_path):
    lab = Lab(tmp_path)
    path = lab.lock()
    record = json.loads(path.read_text())
    assert record["spec_hash"] == ep._record_hash(record)
    before = path.read_bytes()
    spec = tmp_path / "spec.json"
    proc = lab.run("--prereg-lock", str(spec))
    assert proc.returncode == 2 and "already exists" in proc.stderr
    assert path.read_bytes() == before
    assert_no_real_claude(lab, ran=False)


def test_lock_lists_every_problem_naming_the_field(tmp_path):
    lab = Lab(tmp_path)
    bad = dict(SPEC, primary_metric="nope", sample_size=0, secondary_metrics=["nope"],
               eval_ids=["ghost"])
    del bad["stop_rule"]
    spec = tmp_path / "bad.json"
    spec.write_text(json.dumps(bad))
    proc = lab.run("--prereg-lock", str(spec))
    assert proc.returncode == 2
    for field in ("primary_metric: unknown", "stop_rule: required", "sample_size:",
                  "secondary_metrics: must not contain", "eval_ids: unknown eval 'ghost'"):
        assert field in proc.stderr
    assert not lab.prereg.exists() or not list(lab.prereg.iterdir())


def test_tampered_record_refused_before_any_spend(tmp_path):
    lab = Lab(tmp_path)
    path = lab.lock()
    record = json.loads(path.read_text())
    record["spec"]["threshold"] = 0.1
    path.write_text(json.dumps(record))
    proc = lab.run("--prereg", str(path), "--trials", "2", "--json")
    assert proc.returncode == 2 and "RECORD_TAMPERED" in proc.stderr
    assert_no_real_claude(lab, ran=False)


def test_verdict_math_and_boundaries():
    def verdict(direction, threshold, stats):
        rec = _record(direction=direction, threshold=threshold)
        block = ep.evaluate_run(rec, _run(rec, stats))
        return {m: v["pass_pow_k"]["verdict"] for m, v in block["models"].items()}

    stats = [_st("m", 0.25)]
    assert verdict("gte", 0.8, stats) == {"m": "NOT_CONFIRMED"}
    assert verdict("gte", 0.25, stats) == {"m": "CONFIRMED"}
    assert verdict("lt", 0.25, stats) == {"m": "NOT_CONFIRMED"}
    two = [_st("a", 0.9), _st("b", 0.1)]
    assert verdict("gte", 0.8, two) == {"a": "CONFIRMED", "b": "NOT_CONFIRMED"}


def test_unregistered_metrics_are_exploratory_without_verdict():
    rec = _record()
    block = ep.evaluate_run(rec, _run(rec, [_st("m", 0.9)]))
    assert "pass_at_k" in block["exploratory"] and "pass_pow_k" not in block["exploratory"]
    assert "pass_at_k" not in block["models"]["m"]


def test_verify_catches_edits_made_after_the_run():
    rec = _record()
    report = _report(rec, [_st("m", 0.9)])
    assert ep.verify_report(report, rec, NOW) == []

    added = copy.deepcopy(rec)
    added["spec"]["secondary_metrics"] = ["pass_rate"]
    assert "METRIC_ADDED pass_rate" in ep.verify_report(report, added, NOW)

    moved = copy.deepcopy(rec)
    moved["spec"]["threshold"] = 0.5
    moved["spec_hash"] = ep._record_hash(moved)  # hash recomputed by hand
    assert ep.check_record(moved, NOW) == []
    assert "SPEC_CHANGED threshold" in ep.verify_report(report, moved, NOW)

    removed = copy.deepcopy(rec)
    removed["spec"]["secondary_metrics"] = []
    assert "METRIC_REMOVED pass_rate" in ep.verify_report(
        _report(_record(secondary_metrics=["pass_rate"]), [_st("m", 0.9)]), removed, NOW)


def test_locked_after_run_and_verdict_mismatch():
    rec = _record()
    report = _report(rec, [_st("m", 0.9)])
    late = copy.deepcopy(rec)
    late["locked_at"] = "2026-07-01T00:00:00Z"
    late["spec_hash"] = ep._record_hash(late)
    report["prereg"]["spec_hash"] = late["spec_hash"]
    assert any(f.startswith("LOCKED_AFTER_RUN") for f in ep.verify_report(
        report, late, "2026-08-01T00:00:00Z"))

    weak = [_st("m", 0.1)]
    forged = _report(rec, weak)
    forged["prereg"]["models"]["m"]["pass_pow_k"]["verdict"] = "CONFIRMED"
    assert any(f.startswith("VERDICT_MISMATCH") for f in ep.verify_report(forged, rec, NOW))


def test_definitions_changed_is_warning_only():
    rec = _record()
    assert ep.definition_warnings(rec, {"e1": "sha256:bb"}) == ["DEFINITIONS_CHANGED e1"]
    assert ep.definition_warnings(rec, {"e1": "sha256:aa"}) == []
    moved = _run(rec, [_st("m", 0.9)], digests={"e1": "sha256:bb"})
    block = ep.evaluate_run(rec, moved)
    assert block["warnings"] == ["DEFINITIONS_CHANGED e1"] and block["flags"] == []
    report = {"evals": moved["stats"], "prereg": block}
    assert ep.verify_report(report, rec, NOW) == []


def test_lock_refuses_only(tmp_path):
    lab = Lab(tmp_path)
    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps(SPEC))
    proc = lab.run("--prereg-lock", str(spec), "--only", "t-eval")
    assert proc.returncode == 2 and "--only cannot be combined" in proc.stderr
    assert not lab.prereg.exists() or not list(lab.prereg.iterdir())


def test_verify_refuses_record_path_outside_prereg_dir(tmp_path):
    lab = Lab(tmp_path)
    rec = lab.lock()
    report = tmp_path / "report.json"
    proc = lab.run("--prereg", str(rec), "--trials", "2", "--json")
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    evil = lab.prereg.parent / (lab.prereg.name + "-evil")
    evil.mkdir()
    for outside in (tmp_path / "elsewhere.json", evil / "s1.json"):
        outside.write_text(rec.read_text())
        data["prereg"]["record_path"] = str(outside)
        report.write_text(json.dumps(data))
        out = lab.run("--prereg-verify", str(report))
        assert out.returncode == 2 and "outside PREREG_DIR" in out.stderr
    data["prereg"]["record_path"] = str(rec)
    report.write_text(json.dumps(data))
    assert lab.run("--prereg-verify", str(report)).returncode == 0
    assert_no_real_claude(lab)
