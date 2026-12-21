"""Docs readers mode rig: scripted git answers for fetch, merge-base and the batch diff."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Optional, Sequence, Tuple

from claudekit.queue.runner_docs_readers import READER_TESTS
from claudekit.queue.runner_git import ExecResult
from claudekit.queue.runner_work import Worker
from queue_flow.helpers.runner_fakes import (
    BATCH,
    NONCE,
    SHA,
    START_PID,
    FakeExec,
    FakeProcess,
    make_runner,
)

TRUNK, BASE = "e" * 40, "f" * 40
GREEN = "3 passed in 1.00s\n"
SHAPE = ["-q", "-rfE", "-p", "no:cacheprovider"]


class DiffExec(FakeExec):
    """FakeExec that also answers the readers-mode git calls; ``fail`` names one step."""

    def __init__(self, diff: str, fail: Optional[str] = None) -> None:
        super().__init__()
        self.diff, self.broken = diff, fail

    def __call__(self, argv: Sequence[str], cwd: Optional[Path], timeout: float) -> ExecResult:
        args = list(argv)
        for step in ("fetch", "merge-base", "diff"):
            if step in args and self.broken == step:
                self.calls.append(args)
                return ExecResult(1, "", "scripted failure")
        if "merge-base" in args:
            self.calls.append(args)
            return ExecResult(0, BASE + "\n")
        if "diff" in args:
            self.calls.append(args)
            return ExecResult(0, self.diff)
        if any(a.endswith("^{commit}") and "docs-base" in a for a in args):
            self.calls.append(args)
            return ExecResult(0, TRUNK + "\n")
        return super().__call__(argv, cwd, timeout)


def nz(*pairs: Tuple[str, str]) -> str:
    """``git diff --name-status -z --no-renames`` output."""
    return "".join(f"{st}\0{path}\0" for st, path in pairs)


def run_batch(tmp_path: Path, pairs: Sequence[Tuple[str, str]], fail: Optional[str] = None,
              enabled: bool = True, readers_present: bool = True, kind: str = "start",
              extra: Optional[Dict[str, object]] = None):
    """Run one worker job; returns (rig, result body)."""
    over: Dict[str, object] = {"suite_workers": 0, "docs_only_readers": enabled}
    over.update(extra or {})
    rig = make_runner(tmp_path, **over)
    rig.exec = DiffExec(nz(*pairs), fail)
    job = rig.write_job(kind, ["tests/a.py::t"] if kind == "failing" else ())
    assert rig.lock.acquire(BATCH, NONCE, "start", START_PID, 120).status == "acquired"
    if readers_present:
        for rel in {t.split("::")[0] for t in READER_TESTS}:
            (rig.cfg.worktree(BATCH) / rel).parent.mkdir(parents=True, exist_ok=True)
            (rig.cfg.worktree(BATCH) / rel).write_text("", encoding="utf-8")
    rig.spawn.queue = [FakeProcess(0, [None, None]), FakeProcess(0, [0])]
    rig.spawn.suite_log = GREEN
    Worker(rig.work_deps(git=True)).run(job)
    name = "failing.result.json" if kind == "failing" else "result.json"
    return rig, json.loads((rig.run_dir() / name).read_text(encoding="utf-8"))


def pytest_argv(rig):
    return [c["argv"] for c in rig.spawn.calls if "pytest" in c["argv"]]


__all__ = ["run_batch", "pytest_argv", "nz", "SHA"]
