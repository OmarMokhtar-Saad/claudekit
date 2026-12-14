"""Pre-registration on the live path: exit codes and deviations (stub model, offline)."""
import os

os.environ["ECC_HOOK_PROFILE"] = "minimal"

from prereg_helpers import Lab, assert_no_real_claude, codes, report_of  # noqa: E402


def test_prereg_flag_changes_exit_code_only_when_given(tmp_path):
    lab = Lab(tmp_path)
    rec = lab.lock(sample_size=4)
    plain = lab.run("--trials", "2", "--json")
    withp = lab.run("--prereg", str(rec), "--trials", "2", "--json")
    assert plain.returncode == 0
    assert withp.returncode == 3
    assert "SAMPLE_SIZE_DEVIATION" in codes(withp)
    assert_no_real_claude(lab, ran=True)


def test_confirmed_without_flags(tmp_path):
    lab = Lab(tmp_path)
    rec = lab.lock(sample_size=2, threshold=0.9)
    proc = lab.run("--prereg", str(rec), "--trials", "2", "--k", "2", "--json")
    assert proc.returncode == 0, proc.stderr
    block = report_of(proc)["prereg"]
    assert block["flags"] == []
    assert block["record_path"] == rec.relative_to(lab.prereg).as_posix()
    verdicts = [m["pass_pow_k"]["verdict"] for m in block["models"].values()]
    assert verdicts == ["CONFIRMED"]
    assert_no_real_claude(lab, ran=True)


def test_not_confirmed_stays_exit_zero(tmp_path):
    lab = Lab(tmp_path)
    rec = lab.lock(sample_size=2, direction="lt", threshold=0.5)
    proc = lab.run("--prereg", str(rec), "--trials", "2", "--k", "2", "--json")
    assert proc.returncode == 0, proc.stderr
    block = report_of(proc)["prereg"]
    assert [m["pass_pow_k"]["verdict"] for m in block["models"].values()] == ["NOT_CONFIRMED"]
    assert_no_real_claude(lab, ran=True)


def test_eval_failure_beats_flag(tmp_path):
    lab = Lab(tmp_path, mode="alternate")
    rec = lab.lock(sample_size=2)
    args = ("--trials", "4", "--k", "2", "--json")
    plain = lab.run(*args)
    withp = lab.run("--prereg", str(rec), *args)
    assert plain.returncode == 1
    assert withp.returncode == plain.returncode
    assert "SAMPLE_SIZE_DEVIATION" in codes(withp)
    assert_no_real_claude(lab, ran=True)


def test_definition_change_is_a_warning_not_a_failure(tmp_path):
    lab = Lab(tmp_path)
    rec = lab.lock(sample_size=2)
    # The digest covers the fingerprint inputs, `checks` and `max_cost_usd`;
    # `description` is not scored, so changing it must not warn.
    d = lab.read_def("t-eval")
    d["description"] = "reworded"
    lab.write_def("t-eval", d)
    quiet = lab.run("--prereg", str(rec), "--trials", "2", "--json")
    assert quiet.returncode == 0
    assert "DEFINITIONS_CHANGED" not in quiet.stderr
    d["checks"][0]["pattern"] = "PASS.*"
    lab.write_def("t-eval", d)
    proc = lab.run("--prereg", str(rec), "--trials", "2", "--json")
    assert proc.returncode == 0, proc.stderr
    block = report_of(proc)["prereg"]
    assert block["flags"] == []
    assert block["warnings"] == ["DEFINITIONS_CHANGED t-eval"]
    assert "warning: DEFINITIONS_CHANGED t-eval" in proc.stderr
    assert proc.stderr.index("warning: DEFINITIONS_CHANGED") < proc.stderr.index(
        "===== EVAL REPORT =====")
    assert_no_real_claude(lab, ran=True)


def test_tampered_record_refused_before_spend(tmp_path):
    lab = Lab(tmp_path)
    rec = lab.lock(sample_size=2)
    rec.write_text(rec.read_text().replace("0.8", "0.1"))
    proc = lab.run("--prereg", str(rec), "--trials", "2", "--json")
    assert proc.returncode == 2
    assert "RECORD_TAMPERED" in proc.stderr
    assert_no_real_claude(lab, ran=False)
