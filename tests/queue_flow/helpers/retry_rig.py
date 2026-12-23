"""Retry rig: a red batch suite followed by one scripted rerun of the failed ids."""
from __future__ import annotations

import os
import subprocess
from dataclasses import replace

from queue_flow.helpers import suite_rig
from queue_flow.helpers.docs_rig import DiffExec
from queue_flow.helpers.quarantine_logs import segment
from queue_flow.helpers.runner_fakes import BATCH, FakeProcess

PASSED = "1 passed in 0.10s\n"


class HookExec(DiffExec):
    """DiffExec that runs ``on_diff`` during the diff and may answer merge-base with ``base``."""

    def __init__(self, on_diff=lambda: None, base: str = "") -> None:
        super().__init__("")
        self.on_diff, self.merge_base = on_diff, base

    def __call__(self, argv, cwd, timeout):
        res = super().__call__(argv, cwd, timeout)
        if "diff" in argv:
            self.on_diff()
        if self.merge_base and "merge-base" in argv:
            return replace(res, stdout=self.merge_base + "\n")
        return res


class _RealProc:
    def __init__(self, popen):
        self.popen, self.pid = popen, popen.pid if popen else 1

    def poll(self):
        return self.popen.poll() if self.popen else 0


def real_spawn(argv, cwd, env, log_path):
    """A real subprocess for every argv but caffeinate."""
    if argv[0] == "caffeinate":
        return _RealProc(None)
    with open(log_path or os.devnull, "ab") as log:
        return _RealProc(subprocess.Popen(list(argv), cwd=cwd, env=env, stdout=log, stderr=log))


_KNOBS = {"p2": (0,), "workers": 0, "kind": "start", "changed": "", "broken": None,
          "files": ("tests/test_a.py",)}


def retry_rig(tmp_path, p1=(1,), retry=(0,), logs=None, **knobs):
    """A red batch suite with one queued rerun; knobs override _KNOBS."""
    unknown = set(knobs) - set(_KNOBS)
    assert not unknown, "unknown retry_rig knobs: %s" % sorted(unknown)
    k = {**_KNOBS, **knobs}
    p2, workers, kind = k["p2"], k["workers"], k["kind"]
    changed, broken, files = k["changed"], k["broken"], k["files"]
    if logs is None:
        logs = [segment(), *([PASSED] if workers else []), PASSED]
    tests = ["tests/test_a.py::test_flaky"] if kind == "failing" else ()
    rig, job = suite_rig.rig_for(tmp_path, p1, p2, logs, workers, kind, tests)
    rig.spawn.queue.append(FakeProcess(0, list(retry)))
    for name in files:
        path = rig.cfg.worktree(BATCH) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")
    rig.exec = DiffExec(changed, broken)
    return rig, job


def run_retry(rig, job, cancelled=lambda: False, **deps_over):
    # git=True: without an exec the worker never retries
    deps = replace(rig.work_deps(cancelled, git=True), **deps_over)
    return suite_rig.run(rig, job, deps=deps)


def retries(rig):
    return [c for c in rig.spawn.calls if c["logfile"] and c["logfile"].name == "retry.log"]
