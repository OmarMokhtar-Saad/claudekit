"""Prereg numeric bounds: non-finite numbers and sample_size cap (offline)."""
import importlib.util
import json
import os

os.environ["ECC_HOOK_PROFILE"] = "minimal"

import pytest  # noqa: E402
from prereg_helpers import ROOT, SPEC, Lab  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "evalprereg_bounds_under_test", ROOT / "scripts" / "evalprereg.py")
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


def _run(stats):
    return {"digests_now": {"e1": "sha256:aa"}, "stats": stats,
            "total_cost": 0.1, "trials": 4, "started_at": NOW}


def _report(record, stats):
    return {"evals": stats, "prereg": ep.evaluate_run(record, _run(stats))}


def _problems(**over):
    return ep.validate_spec(dict(SPEC, **over), ["e1"])


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_validate_spec_rejects_nan_and_infinite_thresholds_that_used_to_be_accepted(bad):
    assert "threshold: must be a finite number" in _problems(threshold=bad)


def test_validate_spec_rejects_infinite_cost_cap_and_survives_huge_ints():
    assert "max_total_cost_usd: must be a finite number > 0" in _problems(
        max_total_cost_usd=float("inf"))
    _problems(threshold=10 ** 400)  # must not raise OverflowError


@pytest.mark.parametrize("literal", ["NaN", "Infinity", "-Infinity", "1e999"])
def test_prereg_lock_refuses_literal_NaN_Infinity_and_1e999_that_used_to_lock(
        tmp_path, literal):
    lab = Lab(tmp_path)
    text = json.dumps(SPEC).replace("0.8", literal)
    path = tmp_path / "spec.json"
    path.write_text(text)
    proc = lab.run("--prereg-lock", str(path))
    assert proc.returncode == 2, proc.stderr
    assert not lab.prereg.exists() or not list(lab.prereg.iterdir())


def test_verify_flags_a_NaN_report_value_that_used_to_pass_clean():
    record = _record()
    stats = [_st("opus", 1.0)]
    report = _report(record, stats)
    assert ep.verify_report(report, record, NOW) == []
    report["prereg"]["models"]["opus"]["pass_pow_k"]["value"] = float("nan")
    flags = ep.verify_report(report, record, NOW)
    assert any(f.startswith("VERDICT_MISMATCH") for f in flags), flags


def test_verify_of_a_record_locked_with_NaN_before_the_fix_flags_without_crashing(
        tmp_path):
    lab = Lab(tmp_path)
    spec = dict(SPEC, threshold=float("nan"))
    record = ep.build_record(spec, {"t-eval": "sha256:aa"}, LOCKED)
    lab.prereg.mkdir()
    (lab.prereg / "s1.json").write_text(json.dumps(record))
    report = tmp_path / "report.json"
    report.write_text(json.dumps({"evals": [], "prereg": {}}))
    proc = lab.run("--prereg-verify", str(report), "--prereg", str(lab.prereg / "s1.json"))
    assert "Traceback" not in proc.stderr, proc.stderr
    assert proc.returncode == 3, (proc.returncode, proc.stderr, proc.stdout)


def test_sample_size_above_the_cap_used_to_lock_without_limit():
    assert "sample_size: must be an integer from 1 to 1000" in _problems(sample_size=1001)
    assert "sample_size: must be an integer from 1 to 1000" in _problems(sample_size=10 ** 30)
    assert _problems(sample_size=1000) == []
    for bad in (True, 2.0, 0):
        assert any(p.startswith("sample_size") for p in _problems(sample_size=bad))
