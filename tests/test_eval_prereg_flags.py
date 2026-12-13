"""Pre-registration flag codes, refusals and the verify round trip (stub model)."""
import json
import os

os.environ["ECC_HOOK_PROFILE"] = "minimal"

from prereg_helpers import Lab, assert_no_real_claude, codes, report_of  # noqa: E402


def test_stop_rule_violated(tmp_path):
    lab = Lab(tmp_path)
    rec = lab.lock(sample_size=4, max_total_cost_usd=0.01)
    proc = lab.run("--prereg", str(rec), "--trials", "4", "--json")
    assert proc.returncode == 3
    assert codes(proc) == ["STOP_RULE_VIOLATED"]
    assert_no_real_claude(lab, ran=True)


def test_model_not_registered(tmp_path):
    lab = Lab(tmp_path)
    rec = lab.lock(models=["a"])
    proc = lab.run("--prereg", str(rec), "--trials", "2", "--model", "b", "--json")
    assert proc.returncode == 3
    assert "MODEL_NOT_REGISTERED" in codes(proc)
    assert_no_real_claude(lab, ran=True)


def test_eval_missing_with_only(tmp_path):
    lab = Lab(tmp_path, ids=("e-one", "e-two"))
    rec = lab.lock(eval_ids=["e-one", "e-two"])
    proc = lab.run("--prereg", str(rec), "--trials", "2", "--only", "e-one", "--json")
    assert proc.returncode == 3
    assert "EVAL_MISSING e-two" in report_of(proc)["prereg"]["flags"]
    assert_no_real_claude(lab, ran=True)


def test_unregistered_metrics_are_exploratory(tmp_path):
    lab = Lab(tmp_path)
    rec = lab.lock()
    proc = lab.run("--prereg", str(rec), "--trials", "2", "--json")
    block = report_of(proc)["prereg"]
    assert "pass_at_k" in block["exploratory"]
    assert "pass_at_k" in proc.stderr
    for metrics in block["models"].values():
        assert "pass_at_k" not in metrics
    assert_no_real_claude(lab, ran=True)


def test_prereg_refused_with_unsupported_modes(tmp_path):
    lab = Lab(tmp_path)
    rec = lab.lock()
    for extra in (["--replay"], ["--inject", "refusal"], ["--dry-run"], ["--list"],
                  ["--validate-oracle"]):
        proc = lab.run("--prereg", str(rec), *extra)
        assert proc.returncode == 2, extra
    assert_no_real_claude(lab, ran=False)


def test_verify_round_trip(tmp_path):
    lab = Lab(tmp_path)
    rec = lab.lock()
    proc = lab.run("--prereg", str(rec), "--trials", "2", "--json")
    assert proc.returncode == 0, proc.stderr
    report = tmp_path / "report.json"
    report.write_text(proc.stdout)
    assert lab.run("--prereg-verify", str(report)).returncode == 0
    data = json.loads(rec.read_text())
    data["spec"]["secondary_metrics"] = ["pass_at_k"]
    rec.write_text(json.dumps(data))
    bad = lab.run("--prereg-verify", str(report))
    assert bad.returncode == 3
    assert "METRIC_ADDED pass_at_k" in bad.stdout
    assert_no_real_claude(lab, ran=True)


def test_no_regression_without_prereg(tmp_path):
    (tmp_path / "ok").mkdir()
    (tmp_path / "bad").mkdir()
    ok = Lab(tmp_path / "ok")
    proc = ok.run("--trials", "2", "--json")
    assert proc.returncode == 0
    assert "prereg" not in report_of(proc)
    assert "pre-registration" not in (proc.stdout + proc.stderr).lower()
    bad = Lab(tmp_path / "bad", mode="alternate")
    assert bad.run("--trials", "4", "--k", "2", "--json").returncode == 1
    assert_no_real_claude(ok, ran=True)
