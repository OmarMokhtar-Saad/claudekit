"""The one rerun of a red batch suite: when it runs and what it may change (R1-R12)."""
from __future__ import annotations

import os
import sys
import time
from dataclasses import replace

import pytest

from queue_flow.helpers.quarantine_logs import FAIL_ID, FAILED_LINE, segment
from queue_flow.helpers.retry_rig import PASSED, real_spawn, retries, retry_rig, run_retry
from queue_flow.helpers.runner_fakes import BATCH


def test_r1_pass_on_retry_turns_green(tmp_path):
    rig, job = retry_rig(tmp_path)
    body = run_retry(rig, job)
    assert (body["exit"], body["failed_tests"], body["flaky_tests"]) == (0, [], [FAIL_ID])
    [call] = retries(rig)
    assert call["argv"][3:] == [FAIL_ID, "-q", "-rfE", "-p", "no:cacheprovider"]
    assert (rig.run_dir() / "suite.log").read_text() == segment()


def test_r2_fail_again_stays_red(tmp_path):
    rig, job = retry_rig(tmp_path, workers=6, retry=(1,), logs=[segment(), PASSED, segment()])
    body = run_retry(rig, job)
    assert (body["exit"], body["failed_tests"]) == (1, [FAIL_ID])
    assert body["failures_accounted"] is True and "flaky_tests" not in body
    assert (rig.run_dir() / "suite.log").read_text() == segment() + PASSED
    assert len(retries(rig)) == 1


def test_r3_skipped_on_retry_is_not_a_pass(tmp_path):
    rig, job = retry_rig(tmp_path, logs=[segment(), "1 skipped in 0.10s\n"])
    body = run_retry(rig, job)
    assert body["exit"] == 1 and "flaky_tests" not in body
    assert len(retries(rig)) == 1


def test_r4_failing_kind_is_never_retried(tmp_path):
    rig, job = retry_rig(tmp_path, kind="failing")
    body = run_retry(rig, job)
    assert body["exit"] == 1 and body["failures_accounted"] is True
    assert len(retries(rig)) == 0


@pytest.mark.parametrize("ids, log", [
    (2, segment(FAILED_LINE, "ERROR tests/test_a.py - ImportError", summary="1 failed, 1 error in 0.10s")),
    (2, segment(FAILED_LINE, "ERROR tests/test_a.py::test_b - x", summary="1 failed, 1 error in 0.10s")),
    (1, segment(before="!!!!! Interrupted: stopped !!!!!")),
], ids=["error_module", "error_test", "banner"])
def test_r5_unaccounted_log_is_not_retried(tmp_path, ids, log):
    rig, job = retry_rig(tmp_path, logs=[log, "%d passed in 0.10s\n" % ids])
    assert run_retry(rig, job)["exit"] == 1
    assert len(retries(rig)) == 0


@pytest.mark.parametrize("count, exit_code, runs", [(20, 0, 1), (21, 1, 0)], ids=["r6a", "r6b"])
def test_r6_retry_is_capped_at_20_ids(tmp_path, count, exit_code, runs):
    lines = ["FAILED tests/test_a.py::t%d - x" % i for i in range(count)]
    logs = [segment(*lines, summary="%d failed in 0.10s" % count), "%d passed in 0.10s\n" % count]
    rig, job = retry_rig(tmp_path, logs=logs)
    body = run_retry(rig, job)
    assert body["exit"] == exit_code
    assert body["failures_accounted"] is (count == 21)
    assert len(retries(rig)) == runs


def test_r7_check_id_in_the_suite_list_blocks_the_retry(tmp_path):
    logs = [segment(FAILED_LINE, "FAILED checks:x - boom", summary="2 failed in 0.10s"),
            "2 passed in 0.10s\n"]
    rig, job = retry_rig(tmp_path, logs=logs, files=("tests/test_a.py", "checks:x"))
    body = run_retry(rig, job)
    assert body["exit"] == 1 and "checks:x" in body["failed_tests"]
    assert body["failures_accounted"] is True
    assert len(retries(rig)) == 0


def test_r8_retry_that_cannot_spawn_leaves_the_red_result(tmp_path):
    rig, job = retry_rig(tmp_path)
    attempts = []

    def spawn(argv, cwd, env, logfile):
        if logfile is not None and logfile.name == "retry.log":
            attempts.append(argv)
            raise OSError("no fork")
        return rig.spawn(argv, cwd, env, logfile)

    body = run_retry(rig, job, spawn=spawn)
    assert body["exit"] == 1 and "infra_fault" not in body
    assert len(attempts) == 1


@pytest.mark.parametrize("workers", [0, 2])
def test_r9_real_pytest_flake_is_listed(tmp_path, workers):
    if workers:
        pytest.importorskip("xdist")
    rig, job = retry_rig(tmp_path, workers=workers)
    rig.cfg = replace(rig.cfg, python=sys.executable)
    tests = rig.cfg.worktree(BATCH) / "tests"
    (tests / "marker").write_text("")
    (tests / "test_a.py").write_text(
        "from pathlib import Path\n\n\ndef test_flaky():\n"
        "    marker = Path(__file__).with_name('marker')\n"
        "    if marker.exists():\n        marker.unlink()\n        assert 0\n\n\n"
        "def test_ok():\n    pass\n")
    body = run_retry(rig, job, spawn=real_spawn, environ=dict(os.environ),
                     sleep=lambda s: time.sleep(0.05))
    assert (body["exit"], body["flaky_tests"]) == (0, [FAIL_ID])


def test_r10_corrupt_gate_is_not_retried(tmp_path):
    rig, job = retry_rig(tmp_path, workers=6, logs=[segment(), "x\n", PASSED])
    assert run_retry(rig, job)["exit"] == 125
    assert len(retries(rig)) == 0


def test_r11_passing_count_with_a_red_exit_is_not_a_pass(tmp_path):
    rig, job = retry_rig(tmp_path, retry=(1,), logs=[segment(), "1 passed, 1 error in 0.10s\n"])
    body = run_retry(rig, job)
    assert body["exit"] == 1 and "flaky_tests" not in body
    assert len(retries(rig)) == 1


def test_r12_fewer_passed_than_retried_ids_is_not_a_pass(tmp_path):
    lines = ["FAILED tests/test_a.py::t%d - x" % i for i in range(2)]
    logs = [segment(*lines, summary="2 failed in 0.10s"), "1 passed, 1 skipped in 0.10s\n"]
    rig, job = retry_rig(tmp_path, logs=logs)
    body = run_retry(rig, job)
    assert body["exit"] == 1 and "flaky_tests" not in body
    assert len(retries(rig)) == 1
