"""Shared steps and asserts for the checks pre-pass tests (fakes only)."""
from __future__ import annotations

import json

from claudekit.queue.runner_work import Worker
from queue_flow.helpers.docs_rig import SHAPE


def run(rig, job, name="result.json", **deps):
    Worker(rig.work_deps(**deps)).run(job)
    return json.loads((rig.run_dir() / name).read_text(encoding="utf-8"))


def spawned(rig):
    """Argvs after caffeinate."""
    return [c["argv"] for c in rig.spawn.calls if c["argv"][0] != "caffeinate"]


def pytest_cmd(rig, *targets):
    return [rig.cfg.python, "-m", "pytest", *targets, *SHAPE]


def log_lines(rig, name="suite.log"):
    return (rig.run_dir() / name).read_text(encoding="utf-8").splitlines()


def assert_infra(rig, body):
    assert body["exit"] == 125 and body["infra_fault"] is True and body["failed_tests"] == []
    assert not any("pytest" in argv for argv in spawned(rig))
    assert rig.lock.read() is None
