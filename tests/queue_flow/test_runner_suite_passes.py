"""Runner suite passes: the CI two-pass recipe, exit mapping and one deadline (fakes only)."""
from __future__ import annotations

import json
import signal
from pathlib import Path

import pytest

from claudekit.queue.runner_passes import PassEnv, run_passes
from claudekit.queue.runner_work import Worker
from queue_flow.helpers.runner_fakes import BATCH, NONCE, START_PID, FakeProcess, make_runner

GREEN, NONE = "3 passed in 1.00s\n", "no tests ran in 0.01s\n"
SHAPE = ["-q", "-rfE", "-p", "no:cacheprovider"]


def rig_for(tmp_path, p1, p2=(0,), logs=None, workers=6, kind="start", tests=()):
    tmp_path.mkdir(parents=True, exist_ok=True)
    rig = make_runner(tmp_path, suite_workers=workers, suite_timeout_s=60, renew_s=10)
    job = rig.write_job(kind, tests)
    assert rig.lock.acquire(BATCH, NONCE, "start", START_PID, 120).status == "acquired"
    procs = [FakeProcess(0, [None, None]), FakeProcess(0, list(p1))]
    if workers and kind != "failing":
        procs.append(FakeProcess(0, list(p2)))
    rig.spawn.queue = procs
    if logs is not None:
        rig.spawn.suite_log = list(logs)
    return rig, job


def run(rig, job, cancelled=lambda: False):
    Worker(rig.work_deps(cancelled)).run(job)
    path = rig.run_dir() / "result.json"
    if not path.exists():
        path = rig.run_dir() / "failing.result.json"
    return json.loads(path.read_text(encoding="utf-8"))


def test_two_pass_argv(tmp_path):
    rig, job = rig_for(tmp_path, (0,), logs=[GREEN, GREEN])
    run(rig, job)
    py, paths = rig.cfg.python, list(rig.cfg.suite_paths)
    calls = rig.spawn.calls
    assert len(calls) == 3
    assert calls[1]["argv"] == [py, "-m", "pytest", *paths, *SHAPE, "-m", "not serial",
                                "-n", "6", "--dist", "loadfile"]
    assert calls[2]["argv"] == [py, "-m", "pytest", *paths, *SHAPE, "-m", "serial"]
    assert all(c["cwd"] == rig.cfg.worktree(BATCH) and c["argv"][:3] == [py, "-m", "pytest"]
               for c in calls[1:])


def test_workers_zero_is_one_plain_pass(tmp_path):
    rig, job = rig_for(tmp_path, (0,), workers=0)
    run(rig, job)
    assert len(rig.spawn.calls) == 2
    assert rig.spawn.calls[1]["argv"] == [rig.cfg.python, "-m", "pytest",
                                          *rig.cfg.suite_paths, *SHAPE]


def test_failing_kind_is_one_pass(tmp_path):
    rig, job = rig_for(tmp_path, (0,), kind="failing", tests=["tests/a.py::t"])
    run(rig, job)
    assert len(rig.spawn.calls) == 2
    assert rig.spawn.calls[1]["argv"] == [rig.cfg.python, "-m", "pytest", "tests/a.py::t", *SHAPE]


@pytest.mark.parametrize("p1,p2,c1,c2,want", [
    (1, 0, GREEN, GREEN, 1), (0, 1, GREEN, GREEN, 1), (1, 2, GREEN, GREEN, 1),
    (3, 0, GREEN, GREEN, 3), (0, 0, GREEN, GREEN, 0), (5, 0, NONE, GREEN, 0),
    (0, 5, GREEN, NONE, 0), (5, 5, NONE, NONE, 5), (5, 0, NONE, NONE, 125),
    (0, 0, NONE, GREEN, 125), (0, 0, GREEN, NONE, 125), (1, 5, GREEN, NONE, 1),
    (5, 1, NONE, GREEN, 1)])
def test_exit_mapping(tmp_path, p1, p2, c1, c2, want):
    rig, job = rig_for(tmp_path, (p1,), (p2,), logs=[c1, c2])
    body = run(rig, job)
    assert body["exit"] == want and len(rig.spawn.calls) == 3
    if want == 125:
        assert "suite_pass" in rig.cfg.log_path.read_text(encoding="utf-8")


def test_single_pass_exit_five_stays_five(tmp_path):
    rig, job = rig_for(tmp_path, (5,), workers=0, logs=[NONE])
    assert run(rig, job)["exit"] == 5


def test_pass1_cap_kills_it_but_pass2_still_runs(tmp_path):
    rig, job = rig_for(tmp_path, (None,) * 200, (0,))
    seen = []
    deps = rig.work_deps()
    real = deps.spawn
    deps.spawn = lambda *a: seen.append(rig.clock.now) or real(*a)
    Worker(deps).run(job)
    body = json.loads((rig.run_dir() / "result.json").read_text(encoding="utf-8"))
    assert body["exit"] == 124 and body["timed_out"] is True and len(rig.spawn.calls) == 3
    assert (5001, signal.SIGTERM) in rig.kill.calls
    assert (seen[2] - seen[0]).total_seconds() >= 48


def test_pass2_gets_the_remaining_budget(tmp_path):
    rig, job = rig_for(tmp_path, (None,) * 40 + (1,), (None,) * 200)
    body = run(rig, job)
    assert body["exit"] == 124 and body["timed_out"] is True and body["duration_s"] < 70


def test_timeout_in_the_gap_never_spawns_pass_two(tmp_path):
    ticks = iter([0, 0, 61])
    started, killed = [], []

    class Done:
        pid = 1

        def poll(self):
            return 0

    env = PassEnv(start=lambda argv: started.append(argv) or Done(), kill=killed.append,
                  renew=lambda: True, clock=lambda: next(ticks), sleep=lambda s: None,
                  cancelled=lambda: False, budget_s=60, renew_s=30,
                  log_path=Path(tmp_path / "none.log"), fault_exit=125, note=lambda m: None)
    res = run_passes([["a"], ["b"]], env)
    assert res.stop == "timeout" and len(started) == 1 and killed == []


@pytest.mark.parametrize("p1", [(None,) * 5, (1,)])
def test_cancel_during_pass1_or_in_the_gap(tmp_path, p1):
    rig, job = rig_for(tmp_path, p1)
    body = run(rig, job, cancelled=lambda: len(rig.spawn.calls) >= 2)
    assert body["exit"] == 143 and body["cancelled"] is True and len(rig.spawn.calls) == 2


@pytest.mark.parametrize("p1", [(None,) * 15, (None,) * 10 + (0,)])
def test_lost_lease_during_pass1_or_in_the_gap(tmp_path, p1):
    rig, job = rig_for(tmp_path, p1)
    rig.lock.renew = lambda *a: False
    body = run(rig, job)
    assert body["exit"] == 126 and body["lost"] is True and len(rig.spawn.calls) == 2
    assert rig.lock.read() is not None


def test_renew_cadence_carries_over_pass_two(tmp_path):
    rig, job = rig_for(tmp_path, (None,) * 15 + (0,), (None,) * 10 + (0,), logs=[GREEN, GREEN])
    calls, real = [], rig.lock.renew
    rig.lock.renew = lambda *a: calls.append(1) or real(*a)
    run(rig, job)
    assert len(calls) == 2


def test_failed_ids_from_both_passes_survive_a_big_pass_two(tmp_path):
    """Each pass segment gets its own tail: >2 MB of pass-2 output must not hide pass 1's FAILED."""
    filler = ("." * 99 + "\n") * (25 * 1024)  # ~2.5 MB, more than TAIL_BYTES
    p1_log = "FAILED tests/test_a.py::test_one - boom\n1 failed, 2 passed in 1.00s\n"
    p2_log = filler + "FAILED tests/test_b.py::test_two - boom\n1 failed in 1.00s\n"
    rig, job = rig_for(tmp_path, [1], [1], logs=[p1_log, p2_log])
    got = run(rig, job)
    assert got["exit"] == 1
    assert got["failed_tests"] == ["tests/test_a.py::test_one", "tests/test_b.py::test_two"]
