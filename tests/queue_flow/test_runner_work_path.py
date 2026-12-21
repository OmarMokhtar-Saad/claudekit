"""Worker child env: the runner venv's bin dir leads PATH (sshd forced command has a bare PATH)."""

from __future__ import annotations

import dataclasses
import os

from claudekit.queue.runner_work import Worker
from queue_flow.helpers.runner_fakes import BATCH, NONCE, START_PID, FakeProcess, make_runner


def suite_env(tmp_path, environ, python=None):
    tmp_path.mkdir(parents=True, exist_ok=True)
    rig = make_runner(tmp_path, python=python or str(tmp_path / "venv" / "bin" / "python"))
    job = rig.write_job("start", ())
    assert rig.lock.acquire(BATCH, NONCE, "start", START_PID, 120).status == "acquired"
    rig.spawn.queue = [FakeProcess(0, [None, None]), FakeProcess(0, [0])]
    deps = dataclasses.replace(rig.work_deps(), environ=environ)
    Worker(deps).run(job)
    venv_bin = os.path.dirname(rig.cfg.python)
    return venv_bin, [c["env"] for c in rig.spawn.calls]


def test_venv_bin_is_first_on_path(tmp_path):
    venv_bin, envs = suite_env(tmp_path, {"PATH": "/usr/bin:/bin", "HOME": "/h"})
    assert envs and all(e["PATH"] == os.pathsep.join([venv_bin, "/usr/bin", "/bin"]) for e in envs)


def test_venv_bin_not_duplicated_when_already_first(tmp_path):
    py = str(tmp_path / "v" / "bin" / "python")
    venv_bin = os.path.dirname(py)
    _, envs = suite_env(tmp_path, {"PATH": f"{venv_bin}:/bin:{venv_bin}"}, python=py)
    assert envs and all(e["PATH"] == f"{venv_bin}:/bin" for e in envs)


def test_missing_path_still_gets_venv_bin(tmp_path):
    venv_bin, envs = suite_env(tmp_path, {"HOME": "/h", "GH_TOKEN": "t"})
    assert envs and all(e["PATH"] == venv_bin for e in envs)
    assert all("GH_TOKEN" not in e for e in envs)


def test_bare_python_name_leaves_path_unchanged(tmp_path):
    _, envs = suite_env(tmp_path, {"PATH": "/usr/bin:/bin"}, python="python3")
    assert envs and all(e["PATH"] == "/usr/bin:/bin" for e in envs)
