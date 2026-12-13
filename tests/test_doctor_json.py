"""`ck doctor --json`: one JSON object on stdout, exit code and human output unchanged."""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from claudekit.cli import doctor_report, main  # noqa: E402

BASH = shutil.which("bash")
RUNNABLE = ("ck ", "bash ", "brew ", "apt-get ", "python3 ", "pip ", "chmod ", "git ")
VERDICT = re.compile(r"^(PASS|WARN|FAIL) .+ — next: .+$")
KEYS = {"schema_version", "kit_version", "root", "exit_code", "ok", "strict", "min_score",
        "score", "summary", "verdict", "next", "checks", "log"}


def _env():
    return dict(os.environ, PYTHONPATH=str(ROOT / "src"), ECC_HOOK_PROFILE="minimal")


def ck(*args, cwd):
    return subprocess.run([sys.executable, "-m", "claudekit.cli.main", *args],
                          capture_output=True, text=True, cwd=str(cwd), env=_env(),
                          timeout=300)


def install(tmp_path, flag="--minimal"):
    target = tmp_path / "proj"
    target.mkdir()
    r = subprocess.run([BASH, str(ROOT / "install.sh"), str(target), flag, "--force",
                        "--yes"], capture_output=True, text=True, env=_env(), timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr
    return target


def report(*args, cwd):
    r = ck("doctor", "--json", *args, cwd=cwd)
    return r, json.loads(r.stdout)


def test_uninstalled_dir_reports_fail_with_ck_init(tmp_path):
    r, rep = report(cwd=tmp_path)
    assert r.returncode == 1 and r.stderr == ""
    assert rep["exit_code"] == 1 and rep["ok"] is False and rep["next"] == "ck init"
    entry = next(c for c in rep["checks"] if c["name"] == ".claude/ directory exists")
    assert entry["status"] == "fail" and entry["fix_next"] == "ck init"


@pytest.mark.skipif(BASH is None, reason="bash required")
def test_fresh_install_schema(tmp_path):
    target = install(tmp_path)
    r, rep = report(str(target), cwd=tmp_path)
    assert KEYS <= set(rep) and r.stderr == ""
    s = rep["summary"]
    assert len(rep["checks"]) == s["passed"] + s["warned"] + s["failed"] + s["skipped"]
    assert isinstance(rep["score"], int) and 0 <= rep["score"] <= 100
    for c in rep["checks"]:
        assert c["status"] in ("pass", "warn", "fail", "skip")
        if c["status"] in ("warn", "fail"):
            assert c["fix_next"].startswith(RUNNABLE), c
        else:
            assert c["fix_next"] is None


def _rmtree(rel):
    return lambda t: shutil.rmtree(t / rel)


def _bad_config(t):
    (t / ".claude" / "hooks" / "config.json").write_text("{bad")


@pytest.mark.skipif(BASH is None, reason="bash required")
@pytest.mark.parametrize("breaker", [_rmtree(".claude/commands"), _rmtree(".claude/skills"),
                                     _rmtree(".claude/hooks"), _bad_config])
def test_breakage_carries_runnable_fix(tmp_path, breaker):
    target = install(tmp_path, "--full")
    breaker(target)
    _, rep = report(str(target), cwd=tmp_path)
    failing = [c for c in rep["checks"] if c["status"] == "fail"]
    assert failing
    assert all(c["fix_next"] and c["fix_next"].startswith(RUNNABLE) for c in failing)


@pytest.mark.skipif(BASH is None, reason="bash required")
def test_parity_with_human_run(tmp_path):
    target = install(tmp_path)
    for flags in ([], ["--strict"], ["--min-score", "101"]):
        human = ck("doctor", str(target), *flags, cwd=tmp_path)
        r, rep = report(str(target), *flags, cwd=tmp_path)
        assert rep["exit_code"] == human.returncode == r.returncode
        lines = human.stdout.splitlines()
        assert rep["verdict"] == lines[-1] and VERDICT.match(lines[-1])
        assert "{" not in human.stdout.lstrip()[:1]
        m = re.search(r"Readiness: (\d+)/100", human.stdout)
        assert int(m.group(1)) == rep["score"]


def test_fallbacks_are_runnable_and_report_units():
    assert all(cmd.startswith(RUNNABLE) for _, cmd in doctor_report.FIX_NEXT_FALLBACKS)
    recs = [{"name": "A", "condition": True, "detail": "x", "fix_cmd": None},
            {"name": "B", "condition": "skip", "detail": "", "fix_cmd": None},
            {"name": "Mystery", "condition": False, "detail": "bad", "fix_cmd": None},
            {"name": "C", "condition": False, "detail": "bad", "fix_cmd": "ck init"}]
    rep = doctor_report.build_report(recs, {}, "/r", "1", False, None, 1, "v", [])
    nexts = [c["fix_next"] for c in rep["checks"]]
    assert nexts == [None, None, "ck update", "ck init"]
    assert rep["checks"][0]["detail"] == "" and rep["next"] == "ck update"


def test_non_directory_path_reports_error(tmp_path):
    r, rep = report(str(tmp_path / "nope"), cwd=tmp_path)
    assert r.returncode == 1 and "error" in rep and rep["ok"] is False


def test_exception_in_checks_yields_json_error(monkeypatch, capsys, tmp_path):
    def boom(args, tally):
        raise RuntimeError("boom")

    monkeypatch.setattr(main, "_doctor_checks", boom)
    args = type("A", (), {"path": str(tmp_path), "json": True})()
    assert main.cmd_doctor(args) == 1
    out = capsys.readouterr()
    rep = json.loads(out.out)
    assert rep["ok"] is False and rep["exit_code"] == 1 and "boom" in rep["error"]
    assert out.err == ""
