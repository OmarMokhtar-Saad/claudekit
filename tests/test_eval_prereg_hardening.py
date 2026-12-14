"""Prereg hardening: id newline, MODEL_MISSING, tampered reports, relative record_path."""
import copy
import importlib.util
import json
import os
import shutil

import pytest

os.environ["ECC_HOOK_PROFILE"] = "minimal"

from prereg_helpers import ROOT, SPEC, Lab, report_of  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "evalprereg_hardening", ROOT / "scripts" / "evalprereg.py")
ep = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ep)

NOW, LOCKED = "2026-06-01T00:00:00Z", "2026-05-01T00:00:00Z"


def _st(model, pow_k=1.0, eid="e1"):
    return {"eval": eid, "model": model, "trials": 4, "passes": 2, "k": 2,
            "pass_at_k": 1.0, "pass_pow_k": pow_k, "flaky": False,
            "results": [{"status": "pass", "duration_s": 1.0}]}


def _record(**over):
    spec = dict(SPEC, eval_ids=["e1"], sample_size=4, **over)
    return ep.build_record(spec, {"e1": "sha256:aa"}, LOCKED)


def _block(record, stats):
    run = {"digests_now": {"e1": "sha256:aa"}, "stats": stats, "total_cost": 0.1,
           "trials": 4, "started_at": NOW}
    return ep.evaluate_run(record, run)


def test_id_with_trailing_newline_rejected():
    problems = ep.validate_spec(dict(SPEC, id="s1\n"), ["t-eval"])
    assert any(p.startswith("id:") for p in problems)
    assert ep.validate_spec(SPEC, ["t-eval"]) == []


def test_model_missing_flag():
    rec = _record(models=["a", "b", "c"])
    flags = _block(rec, [_st("a")])["flags"]
    assert "MODEL_MISSING b" in flags and "MODEL_MISSING c" in flags
    assert "MODEL_MISSING a" not in flags
    full = _block(rec, [_st("a"), _st("b"), _st("c")])["flags"]
    assert not [f for f in full if f.startswith("MODEL_MISSING")]


def test_model_missing_flag_on_the_cli(tmp_path):
    lab = Lab(tmp_path)
    rec = lab.lock(models=["a", "b"])
    proc = lab.run("--prereg", str(rec), "--trials", "2", "--model", "a", "--json")
    assert proc.returncode == 3
    assert "MODEL_MISSING b" in report_of(proc)["prereg"]["flags"]


def _tamper_models(r):
    r["prereg"]["models"] = []
    return r


def _tamper_value(r):
    r["prereg"]["models"]["m"]["pass_pow_k"]["value"] = "x"
    return r


def _tamper_evals(r):
    r["evals"] = [{"model": "m"}]
    return r


def _tamper_not_object(r):
    return []


@pytest.mark.parametrize("tamper", [_tamper_models, _tamper_value, _tamper_evals,
                                    _tamper_not_object])
def test_tampered_report_flags_instead_of_crashing(tamper):
    rec = _record()
    stats = [_st("m")]
    report = {"evals": copy.deepcopy(stats), "prereg": _block(rec, stats)}
    report = tamper(report)
    flags = ep.verify_report(report, rec, NOW)
    assert any(f.startswith("RECORD_TAMPERED") for f in flags)


def test_tampered_report_on_the_cli(tmp_path):
    lab = Lab(tmp_path)
    rec = lab.lock()
    data = report_of(lab.run("--prereg", str(rec), "--trials", "2", "--json"))
    data["prereg"]["models"] = []
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(data))
    proc = lab.run("--prereg-verify", str(bad))
    assert proc.returncode == 3 and "RECORD_TAMPERED" in proc.stdout


def test_report_record_path_is_relative_and_survives_a_move(tmp_path):
    lab = Lab(tmp_path)
    rec = lab.lock()
    proc = lab.run("--prereg", str(rec), "--trials", "2", "--json")
    data = report_of(proc)
    assert data["prereg"]["record_path"] == "s1.json"
    report = tmp_path / "report.json"
    report.write_text(json.dumps(data))
    moved = tmp_path / "moved"
    shutil.copytree(lab.prereg, moved)
    lab.env["CK_EVAL_PREREG"] = str(moved)
    assert lab.run("--prereg-verify", str(report)).returncode == 0
    data["prereg"]["record_path"] = "../elsewhere.json"
    report.write_text(json.dumps(data))
    out = lab.run("--prereg-verify", str(report))
    assert out.returncode == 2 and "outside PREREG_DIR" in out.stderr


def test_models_without_eval_ids_means_all_evals():
    spec = dict(SPEC, sample_size=4, models=["m1"])
    record = ep.build_record(spec, {"e1": "sha256:aa"}, LOCKED)
    del record["spec"]["eval_ids"]  # a hand-built record may omit it: absent = all evals
    block = _block(record, [_st("m1")])
    assert "MODEL_MISSING m1" not in block["flags"] and list(block["models"]) == ["m1"]
    report = {"evals": [_st("m1")], "prereg": block}
    assert not [f for f in ep.verify_report(report, record, NOW) if "MISMATCH" in f]
