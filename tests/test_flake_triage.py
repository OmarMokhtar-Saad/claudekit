"""flake_triage.triage: verdicts, exact env/argv, validation, independence, real subprocess."""

import sys

import pytest
from helpers_outcome import FAIL, PASS, FakeRun, load_script

ft = load_script("flake_triage")
BASE = ["pytest", "-q"]


def _t(results, **kw):
    fake = FakeRun(results)
    kw.setdefault("kind", "generic")
    return ft.triage(kw.pop("argv", BASE), kw.pop("test", "t::a"), fake, **kw), fake


def test_verdicts():
    assert _t([FAIL])[0]["verdict"] == "stable-failure"
    assert _t([PASS])[0]["verdict"] == "flake"
    assert _t([FAIL, PASS, FAIL])[0]["verdict"] == "flake"


def test_unmeasured_never_pass_or_fail():
    assert _t([PASS, (0, ""), PASS])[0]["verdict"] == "unmeasured"
    assert _t([PASS, (None, ""), PASS])[0]["verdict"] == "unmeasured"
    assert _t([FAIL, (0, ""), FAIL])[0]["verdict"] == "unmeasured"


def test_call_count_argv_timeout():
    res, fake = _t([PASS], runs=4, timeout=7.5)
    assert len(fake.calls) == 4 and len(res["runs"]) == 4
    assert all(c[0] == BASE + ["t::a"] and c[2] == 7.5 for c in fake.calls)


def test_env_pytest_randomly_present_and_absent():
    base = {"PYTEST_ADDOPTS": "-x", "KEEP": "1"}
    _, fake = _t([PASS], kind="pytest", base_env=base, randomly=True)
    env = fake.calls[0][1]
    assert env["PYTHONHASHSEED"] == "0" and env["KEEP"] == "1"
    assert env["PYTEST_ADDOPTS"] == "-p no:cacheprovider -p no:randomly"
    res, fake = _t([PASS], kind="pytest", base_env=base, randomly=False)
    assert fake.calls[0][1]["PYTEST_ADDOPTS"] == "-p no:cacheprovider"
    assert res["env_overrides"]["replaced_PYTEST_ADDOPTS"] == "-x"


def test_env_generic_drops_ambient_addopts():
    _, fake = _t([PASS], base_env={"PYTEST_ADDOPTS": "-x"}, seed="7")
    env = fake.calls[0][1]
    assert "PYTEST_ADDOPTS" not in env and env["PYTHONHASHSEED"] == "7"


@pytest.mark.parametrize("bad", ["", "-k", "--maxfail=1", "a\nb"])
def test_bad_test_id_rejected_without_running(bad):
    fake = FakeRun([PASS])
    with pytest.raises(ValueError):
        ft.triage(BASE, bad, fake)
    assert fake.calls == []


def test_bad_runs_timeout_argv():
    for kw in ({"runs": 1}, {"timeout": 0}):
        with pytest.raises(ValueError):
            ft.triage(BASE, "t", FakeRun([PASS]), **kw)
    with pytest.raises(ValueError):
        ft.triage([], "t", FakeRun([PASS]))


def test_kind_detection():
    assert ft.detect_kind(["python3", "-m", "pytest", "-q"]) == "pytest"
    assert ft.detect_kind(["go", "test", "-run"]) == "generic"


def test_calls_are_independent():
    a, _ = _t([FAIL], argv=["pytest", "-q"], test="t::a")
    b, _ = _t([PASS], argv=["npm", "test", "--"], test="t::b")
    a2, _ = _t([PASS], argv=["pytest", "-q"], test="t::a")
    a3, _ = _t([FAIL], argv=["pytest", "-q"], test="t::a")
    assert [x["verdict"] for x in (a, b, a2, a3)] == [
        "stable-failure", "flake", "flake", "stable-failure"]


def test_real_timeout_is_unmeasured_and_measured():
    import time
    start = time.time()
    argv = [sys.executable, "-c", "import time; time.sleep(5)"]
    res = ft.triage(argv, "x", ft.default_run, runs=2, timeout=0.5)
    assert res["verdict"] == "unmeasured"
    assert "no exit code" in res["runs"][0]["reasons"][0]
    assert time.time() - start < 3


def test_real_spawn_error_is_unmeasured():
    res = ft.triage(["/nonexistent-cmd-ck-p7"], "x", ft.default_run)
    assert res["verdict"] == "unmeasured"


def test_real_stdout_is_captured_and_parsed():
    argv = [sys.executable, "-c", "print('3 passed in 0.1s')"]
    res = ft.triage(argv, "x", ft.default_run)
    assert res["verdict"] == "flake" and res["runs"][0]["exit_code"] == 0
