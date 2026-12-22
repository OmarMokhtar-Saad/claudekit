"""Bisect jobs on a runner without ``checks_script`` (fakes only)."""
from __future__ import annotations

from queue_flow.helpers.checks_rig import assert_infra, log_lines, pytest_cmd, run, spawned
from queue_flow.helpers.runner_fakes import BATCH, NONCE, START_PID, FakeProcess, make_runner

NOT_SET = "ci checks: job names check ids but checks_script is not set"


def failing(tmp_path, tests):
    rig = make_runner(tmp_path)
    job = rig.write_job("failing", tests)
    assert rig.lock.acquire(BATCH, NONCE, "start", START_PID, 120).status == "acquired"
    rig.cfg.worktree(BATCH).mkdir(parents=True, exist_ok=True)
    rig.spawn.queue = [FakeProcess(0, [None, None]), FakeProcess(0, [0])]
    return rig, run(rig, job, "failing.result.json")


def test_only_check_ids_without_a_script_is_an_infra_fault_not_green(tmp_path):
    rig, body = failing(tmp_path, ["checks:mypy"])
    assert_infra(rig, body)
    assert spawned(rig) == []
    assert NOT_SET in log_lines(rig, "failing.log")


def test_mixed_ids_without_a_script_is_an_infra_fault_and_runs_no_pytest(tmp_path):
    rig, body = failing(tmp_path, ["tests/a.py::t", "checks:ruff"])
    assert_infra(rig, body)
    assert spawned(rig) == []


def test_pytest_ids_without_a_script_run_as_before(tmp_path):
    rig, body = failing(tmp_path, ["tests/a.py::t"])
    assert spawned(rig) == [pytest_cmd(rig, "tests/a.py::t")]
    assert body["exit"] == 0 and "infra_fault" not in body
