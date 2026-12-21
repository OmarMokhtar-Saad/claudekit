"""The checks pre-pass wired into the runner worker (fakes only)."""
from __future__ import annotations

import json

from claudekit.queue.runner_docs_readers import READER_TESTS
from claudekit.queue.runner_work import TAIL_BYTES, Worker
from queue_flow.helpers.docs_rig import SHAPE, run_batch
from queue_flow.helpers.runner_fakes import BATCH, NONCE, START_PID, FakeProcess, make_runner

SCRIPT = "scripts/ci-checks.py"


def add_script(worktree):
    (worktree / "scripts").mkdir(parents=True, exist_ok=True)
    (worktree / SCRIPT).write_text("", encoding="utf-8")


def prepared(tmp_path, job=("start", ()), checks=0, suite=0, logs=("", "")):
    rig = make_runner(tmp_path, checks_script=SCRIPT)
    job = rig.write_job(*job)
    assert rig.lock.acquire(BATCH, NONCE, "start", START_PID, 120).status == "acquired"
    add_script(rig.cfg.worktree(BATCH))
    first = checks if isinstance(checks, FakeProcess) else FakeProcess(0, [checks])
    rig.spawn.queue = [FakeProcess(0, [None, None]), first, FakeProcess(0, [suite])]
    rig.spawn.suite_log = list(logs)
    return rig, job


def run(rig, job, name="result.json", **deps):
    Worker(rig.work_deps(**deps)).run(job)
    return json.loads((rig.run_dir() / name).read_text(encoding="utf-8"))


def spawned(rig):
    """Argvs after caffeinate."""
    return [c["argv"] for c in rig.spawn.calls if c["argv"][0] != "caffeinate"]


def checks_cmd(rig, *only):
    argv = [rig.cfg.python, str(rig.cfg.worktree(BATCH) / SCRIPT)]
    return argv + (["--only", *only] if only else [])


def pytest_cmd(rig, *targets):
    return [rig.cfg.python, "-m", "pytest", *targets, *SHAPE]


def test_green_checks_then_green_suite_runs_both_in_order(tmp_path):
    rig, job = prepared(tmp_path)
    body = run(rig, job)
    assert spawned(rig) == [checks_cmd(rig), pytest_cmd(rig, "tests/")]
    assert body["exit"] == 0 and "infra_fault" not in body
    assert "ci checks: running all" in (rig.run_dir() / "suite.log").read_text(encoding="utf-8")


def test_red_check_fails_batch_and_skips_the_suite(tmp_path):
    rig, job = prepared(tmp_path, checks=1, logs=("FAILED checks:mypy\n",))
    body = run(rig, job)
    assert body["exit"] == 1 and body["failed_tests"] == ["checks:mypy"]
    assert spawned(rig) == [checks_cmd(rig)]


def test_two_red_checks_are_both_reported(tmp_path):
    rig, job = prepared(tmp_path, checks=1, logs=("FAILED checks:ruff\nFAILED checks:mypy\n",))
    assert run(rig, job)["failed_tests"] == ["checks:ruff", "checks:mypy"]


def test_tool_output_lines_do_not_become_failed_tests(tmp_path):
    log = "  FAILED tests/a.py::t\n  ERROR tests/b.py\nFAILED checks:ruff\n"
    rig, job = prepared(tmp_path, checks=1, logs=(log,))
    assert run(rig, job)["failed_tests"] == ["checks:ruff"]


def test_docs_readers_mode_still_runs_checks(tmp_path):
    add_script(tmp_path / "wt" / f"repo-wt-batch-{BATCH}")
    rig, body = run_batch(tmp_path, [("M", "docs/a.md")], extra={"checks_script": SCRIPT})
    assert spawned(rig) == [checks_cmd(rig), pytest_cmd(rig, *READER_TESTS)]
    assert body["docs_readers_run"] is True and body["exit"] == 0


def test_failing_job_with_only_check_ids_runs_only_the_checks_script(tmp_path):
    rig, job = prepared(tmp_path, ("failing", ["checks:mypy"]))
    body = run(rig, job, "failing.result.json")
    assert spawned(rig) == [checks_cmd(rig, "checks:mypy")] and body["exit"] == 0


def test_failing_job_with_mixed_ids_runs_checks_then_only_the_pytest_ids(tmp_path):
    rig, job = prepared(tmp_path, ("failing", ["tests/a.py::t", "checks:ruff"]))
    run(rig, job, "failing.result.json")
    assert spawned(rig) == [checks_cmd(rig, "checks:ruff"), pytest_cmd(rig, "tests/a.py::t")]


def test_failing_job_pytest_ids_only_is_unchanged(tmp_path):
    rig, job = prepared(tmp_path, ("failing", ["tests/a.py::t"]))
    run(rig, job, "failing.result.json")
    assert spawned(rig) == [pytest_cmd(rig, "tests/a.py::t")]


def assert_infra(rig, body):
    assert body["exit"] == 125 and body["infra_fault"] is True and body["failed_tests"] == []
    assert not any("pytest" in argv for argv in spawned(rig))
    assert rig.lock.read() is None


def test_script_exit_3_is_an_infra_fault_not_red(tmp_path):
    rig, job = prepared(tmp_path, checks=3, logs=("FAILED checks:ruff\n",))
    assert_infra(rig, run(rig, job))


def test_unknown_check_id_exit_2_in_a_bisect_worktree_is_an_infra_fault(tmp_path):
    rig, job = prepared(tmp_path, ("failing", ["checks:newer"]), checks=2)
    assert_infra(rig, run(rig, job, "failing.result.json"))


def test_missing_script_is_an_infra_fault(tmp_path):
    rig, job = prepared(tmp_path)
    (rig.cfg.worktree(BATCH) / SCRIPT).unlink()
    assert_infra(rig, run(rig, job))
    assert spawned(rig) == []


class SlowProcess(FakeProcess):
    """Passes, but only after using up the whole budget."""

    def __init__(self, clock, seconds):
        super().__init__(0, [0])
        self.clock, self.seconds = clock, seconds

    def poll(self):
        self.clock.advance(self.seconds)
        return 0


def test_checks_share_the_suite_deadline(tmp_path):
    rig, job = prepared(tmp_path)
    rig.spawn.queue[1] = SlowProcess(rig.clock, rig.cfg.suite_timeout_s)
    body = run(rig, job)
    assert body["timed_out"] is True and body["exit"] == 124
    assert spawned(rig) == [checks_cmd(rig)]


def test_lost_lease_during_checks_kills_the_group_and_writes_lost(tmp_path):
    rig, job = prepared(tmp_path, checks=FakeProcess(0, [None] * 200))
    rig.lock.renew = lambda *a: False
    body = run(rig, job)
    assert body["lost"] is True and body["exit"] == 126 and rig.kill.calls[0][0] == 5001
    assert spawned(rig) == [checks_cmd(rig)]


def test_cancel_during_checks_writes_cancelled(tmp_path):
    rig, job = prepared(tmp_path, checks=FakeProcess(0, [None] * 50))
    body = run(rig, job, cancelled=lambda: len(rig.spawn.calls) >= 2)
    assert body["cancelled"] is True and body["exit"] == 143 and rig.kill.calls[0][0] == 5001
    assert spawned(rig) == [checks_cmd(rig)]


def test_offsets_let_failed_tests_come_from_both_segments(tmp_path):
    suite_log = "x\n" * TAIL_BYTES + "FAILED tests/a.py::t\n"
    rig, job = prepared(tmp_path, suite=1, logs=("FAILED checks:ruff\n", suite_log))
    assert run(rig, job)["failed_tests"] == ["checks:ruff", "tests/a.py::t"]
