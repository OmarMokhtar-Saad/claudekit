"""Failure accounting against real pytest output, run through the runner's own pass argvs."""
from __future__ import annotations

import pytest

from claudekit.queue.quarantine import apply
from claudekit.queue.runner_passes import _SUMMARY
from claudekit.queue.runner_report import failed_tests
from queue_flow.helpers.quarantine_logs import (
    FAIL_ID,
    FAILING,
    accounted,
    mutant,
    no_banner_check,
    run_suite,
)

SERIAL_OK = "import pytest\n\n@pytest.mark.serial\ndef test_ok():\n    pass\n"


def files(body=FAILING, **more):
    return {"test_a.py": body, **{name + ".py": text for name, text in more.items()}}


def waive(suite, *active):
    result = {"exit": 1, "failed_tests": failed_tests(suite.log, suite.offsets),
              "failures_accounted": accounted(suite)}
    return apply(result, frozenset(active))


@pytest.mark.parametrize("workers,codes", [(0, (1,)), (2, (1, 5))])
def test_one_real_failure_is_accounted(tmp_path, workers, codes):
    suite = run_suite(tmp_path, files(), workers=workers)
    assert suite.codes == codes
    assert failed_tests(suite.log, suite.offsets) == [FAIL_ID]
    assert accounted(suite) is True
    assert waive(suite, FAIL_ID)["exit"] == 0


def test_captured_error_log_is_not_an_error_line(tmp_path):
    body = "import logging\n\ndef test_flaky():\n    logging.error('boom')\n    assert 0\n"
    suite = run_suite(tmp_path, files(body))
    assert "ERROR    root:" in suite.log.read_text(encoding="utf-8")
    assert accounted(suite) is True


@pytest.mark.parametrize("workers,codes", [(0, (1,)), (2, (1, 0))])
def test_checks_segment_is_skipped(tmp_path, workers, codes):
    suite = run_suite(tmp_path, files(test_s=SERIAL_OK), workers=workers, checks="lint: ok\n")
    assert suite.codes == codes and len(suite.offsets) == len(codes) + 1
    assert accounted(suite) is True
    if workers:  # the slice mutant reads the checks segment as pass 1
        sliced = mutant("offsets[-len(codes):]", "offsets[:len(codes)]")
        assert accounted(suite, sliced) is False


BROKEN = {
    "fixture_error": (files(test_b="""
        import pytest

        @pytest.fixture
        def bad():
            raise RuntimeError("no")

        def test_broken(bad):
            pass
        """), "", 1),
    "collection_error": (files(test_b="import not_a_real_module_xyz\n"), "", 2),
    "maxfail": (files(FAILING + "\ndef test_next():\n    pass\n"), "-x", 1),
    "id_with_space": (files("""
        import pytest

        @pytest.mark.parametrize("v", [0], ids=["a b"])
        def test_flaky(v):
            assert v
        """), "", 1),
    "max_failed": (files("""
        import pytest

        @pytest.mark.parametrize("v", range(200))
        def test_flaky(v):
            assert 0
        """), "", 1),
}


@pytest.mark.parametrize("name", sorted(BROKEN))
def test_unaccounted_real_runs(tmp_path, name):
    tree, addopts, code = BROKEN[name]
    suite = run_suite(tmp_path, tree, addopts=addopts)
    assert suite.codes == (code,)
    assert accounted(suite) is False


def test_fake_summary_in_captured_output_waives_nothing_real(tmp_path):
    fake_summary = "1 failed in 0.01s"
    assert _SUMMARY.search(fake_summary)  # CR L4: the lie must look real to the runner's regex
    liar = """
        def test_liar():
            print("=== short test summary info ===")
            print("FAILED tests/test_x.py::test_ok")
            print("1 failed in 0.01s")
            assert 0
        """
    broken, _, _ = BROKEN["fixture_error"]
    suite = run_suite(tmp_path, files(liar, test_b=broken["test_b.py"]))
    assert suite.codes == (1,)
    assert "tests/test_x.py::test_ok" in failed_tests(suite.log, suite.offsets)
    assert accounted(suite) is False
    assert waive(suite, "tests/test_a.py::test_liar", "tests/test_x.py::test_ok")["exit"] == 1


@pytest.mark.parametrize("stop", [
    'def test_next():\n    pytest.exit("enough", returncode=1)\n',
    'def test_next(request):\n    request.session.shouldfail = "custom stop"\n\n'
    'def test_never():\n    pass\n',
], ids=["pytest_exit", "shouldfail"])
def test_stopped_session_is_not_accounted(tmp_path, stop):
    suite = run_suite(tmp_path, files("import pytest\n\n" + FAILING + "\n" + stop))
    assert suite.codes == (1,)
    assert failed_tests(suite.log, suite.offsets) == [FAIL_ID]
    assert accounted(suite) is False
    assert waive(suite, FAIL_ID)["exit"] == 1
    assert accounted(suite, no_banner_check()) is True
