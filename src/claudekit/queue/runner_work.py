"""Detached worker: runs the suite in the batch worktree, renews the lease, writes the result.

Entry ``ck queue runner-work --job FILE`` (not reachable through ssh). Every dependency is
injected: spawner, kill, clock, sleep, cancel flag, environment.
"""
from __future__ import annotations

import json
import os
import re
import signal
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

from claudekit.queue import runner_args
from claudekit.queue.lock import KINDS, SuiteLock
from claudekit.queue.runner_config import RunnerConfig
from claudekit.queue.runner_log import RunnerLog

GRACE_S = 10
TAIL_BYTES = 2 * 1024 * 1024
MAX_FAILED = 200
EXIT_TIMEOUT, EXIT_CANCEL, EXIT_FAULT, EXIT_LOST = 124, 143, 125, 126
_FAILED = re.compile(r"(?:FAILED|ERROR) (\S+)")
_ENV_KEYS = ("PATH", "HOME", "LANG")


class JobError(Exception):
    pass


class Proc:
    """What the spawner returns: a pid and a non-blocking exit code."""

    pid: int

    def poll(self) -> Optional[int]:  # pragma: no cover - interface
        raise NotImplementedError


Spawn = Callable[[Sequence[str], Optional[Path], Dict[str, str], Optional[Path]], Proc]


@dataclass
class WorkDeps:
    cfg: RunnerConfig
    lock: SuiteLock
    clock: Callable[[], datetime]
    sleep: Callable[[float], None]
    spawn: Spawn
    kill_group: Callable[[int, int], None]
    log: RunnerLog
    cancelled: Callable[[], bool]
    environ: Mapping[str, str] = field(default_factory=dict)
    pid: int = 0


@dataclass(frozen=True)
class Job:
    batch_id: str
    nonce: str
    sha: str
    kind: str
    tests: List[str]
    worktree: Path


@dataclass
class Outcome:
    exit: int
    timed_out: bool = False
    cancelled: bool = False
    lost: bool = False


def load_job(path: Path, cfg: RunnerConfig) -> Job:
    """Re-validate every field: the job file is input too (defence in depth)."""
    try:
        resolved = Path(path).resolve()
        data = json.loads(resolved.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise JobError("unreadable job") from None
    runs = (cfg.root / "runs").resolve()
    if not isinstance(data, dict) or resolved.name != "job.json" or resolved.parent.parent != runs:
        raise JobError("job outside the runs dir")
    batch_id, tests = str(data.get("batch_id")), data.get("tests", [])
    ok = (runner_args.is_batch_id(batch_id) and resolved.parent.name == batch_id
          and runner_args.is_nonce(data.get("nonce")) and runner_args.is_sha(data.get("sha"))
          and data.get("kind") in KINDS and isinstance(tests, list)
          and all(runner_args.is_test_id(t) for t in tests)
          and (data.get("kind") == "start" or bool(tests)))
    if not ok:
        raise JobError("invalid job fields")
    return Job(batch_id, data["nonce"], data["sha"], data["kind"], list(tests), cfg.worktree(batch_id))


def failed_tests(log_path: Path) -> List[str]:
    try:
        with open(log_path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - TAIL_BYTES))
            text = fh.read().decode("utf-8", "replace")
    except OSError:
        return []
    found: Dict[str, None] = {}
    for line in text.splitlines():
        match = _FAILED.match(line)
        if match and runner_args.is_test_id(match.group(1)):
            found[match.group(1)] = None
    return list(found)[:MAX_FAILED]


class Worker:
    def __init__(self, deps: WorkDeps) -> None:
        self.d = deps

    def run(self, job_path: Path) -> int:
        job = load_job(job_path, self.d.cfg)
        started = self.d.clock()
        try:
            out = self._execute(job)
        except Exception as exc:  # the worker must always write a result and free the lock
            self.d.log.write("alert", "worker_fault", job.batch_id, type(exc).__name__)
            out = Outcome(EXIT_FAULT)
        try:
            self._write_result(job, out, started)
        finally:
            if not out.lost:  # a lost lease belongs to someone else now
                self.d.lock.release(job.batch_id, job.nonce)
        return 0

    def _names(self, job: Job) -> Sequence[str]:
        return ("failing.result.json", "failing.log") if job.kind == "failing" else (
            "result.json", "suite.log")

    def _env(self) -> Dict[str, str]:
        env = {k: self.d.environ[k] for k in _ENV_KEYS if k in self.d.environ}
        env["GIT_TERMINAL_PROMPT"] = "0"
        return env

    def _argv(self, job: Job) -> List[str]:
        cfg = self.d.cfg
        targets = job.tests if job.kind == "failing" else list(cfg.suite_paths)
        return [cfg.python, "-m", "pytest", *targets, "-q", "-rfE", "-p", "no:cacheprovider"]

    def _keep_awake(self) -> None:
        try:
            self.d.spawn(["caffeinate", "-i", "-w", str(self.d.pid)], None, self._env(), None)
        except OSError:
            return

    def _execute(self, job: Job) -> Outcome:
        run_dir = self.d.cfg.run_dir(job.batch_id)
        self._keep_awake()
        proc = self.d.spawn(self._argv(job), job.worktree, self._env(), run_dir / self._names(job)[1])
        t0 = last = self.d.clock()
        while True:
            code = proc.poll()
            if code is not None:
                return Outcome(code)
            now = self.d.clock()
            if self.d.cancelled():
                self._kill(proc)
                return Outcome(EXIT_CANCEL, cancelled=True)
            if (now - t0).total_seconds() >= self.d.cfg.suite_timeout_s:
                self._kill(proc)
                return Outcome(EXIT_TIMEOUT, timed_out=True)
            if (now - last).total_seconds() >= self.d.cfg.renew_s:
                if not self.d.lock.renew(job.batch_id, job.nonce, self.d.cfg.lease_s):
                    self._kill(proc)
                    return Outcome(EXIT_LOST, lost=True)
                last = now
            self.d.sleep(1)

    def _kill(self, proc: Proc) -> None:
        self.d.kill_group(proc.pid, signal.SIGTERM)
        waited = 0
        while proc.poll() is None and waited < GRACE_S:
            self.d.sleep(1)
            waited += 1
        if proc.poll() is None:
            self.d.kill_group(proc.pid, signal.SIGKILL)
            for _ in range(5):
                if proc.poll() is not None:
                    break
                self.d.sleep(1)

    def _write_result(self, job: Job, out: Outcome, started: datetime) -> None:
        result_name, log_name = self._names(job)
        run_dir = self.d.cfg.run_dir(job.batch_id)
        failed = [] if out.lost else failed_tests(run_dir / log_name)
        body: Dict[str, Any] = {
            "version": 1, "batch_id": job.batch_id, "nonce": job.nonce, "sha": job.sha,
            "kind": job.kind, "exit": out.exit, "failed_tests": failed,
            "duration_s": int((self.d.clock() - started).total_seconds()),
            "timed_out": out.timed_out, "cancelled": out.cancelled, "lost": out.lost}
        tmp = run_dir / (result_name + ".tmp")
        tmp.write_text(json.dumps(body, sort_keys=True), encoding="utf-8")
        os.replace(tmp, run_dir / result_name)
