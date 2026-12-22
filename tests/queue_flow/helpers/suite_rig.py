"""Shared runner-suite rig: a locked job with scripted suite processes."""
from __future__ import annotations

import json

from claudekit.queue.runner_work import Worker
from queue_flow.helpers.runner_fakes import BATCH, NONCE, START_PID, FakeProcess, make_runner

GREEN = "3 passed in 1.00s\n"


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


def run(rig, job, cancelled=lambda: False, deps=None):
    Worker(deps or rig.work_deps(cancelled)).run(job)
    path = rig.run_dir() / "result.json"
    if not path.exists():
        path = rig.run_dir() / "failing.result.json"
    return json.loads(path.read_text(encoding="utf-8"))
