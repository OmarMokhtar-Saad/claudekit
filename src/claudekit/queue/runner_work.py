"""Detached worker: runs the suite in the batch worktree, renews the lease, writes the result.

Entry ``ck queue runner-work --job FILE`` (not reachable through ssh). Every dependency is
injected: spawner, kill, clock, sleep, cancel flag, environment.
"""
from __future__ import annotations

import json
import os
import signal
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from claudekit.queue import runner_args
from claudekit.queue.lock import KINDS, SuiteLock
from claudekit.queue.runner_checks import (
    ChecksResult,
    checks_argv,
    remaining_env,
    run_checks,
    script_present,
    split_ids,
)
from claudekit.queue.runner_config import RunnerConfig
from claudekit.queue.runner_docs import DocsOnly, reader_targets
from claudekit.queue.runner_git import Exec
from claudekit.queue.runner_log import RunnerLog
from claudekit.queue.runner_passes import PassEnv, build_passes, run_passes
from claudekit.queue.runner_report import MAX_FAILED as MAX_FAILED
from claudekit.queue.runner_report import TAIL_BYTES as TAIL_BYTES
from claudekit.queue.runner_report import accounted, failed_tests
from claudekit.queue.runner_retry import RetryRun, retry_once
from claudekit.queue.runner_suspend import SuspendWatch, fault_flags, settle, watch_for

GRACE_S = 10
EXIT_TIMEOUT, EXIT_CANCEL, EXIT_FAULT, EXIT_LOST = 124, 143, 125, 126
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
    exec: Optional[Exec] = None  # git runner for the docs-only fast path; None = never skip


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
    offsets: Tuple[int, ...] = ()
    changed: Tuple[str, ...] = ()  # docs readers mode: the doc files the batch changed
    readers: Tuple[str, ...] = ()  # ... and the reader test files run instead of the suite
    infra_fault: bool = False  # the checks could not be trusted: not a red batch
    slept_s: int = 0
    suspended: bool = False
    codes: Tuple[int, ...] = ()  # raw suite pass exits; empty = nothing to account for
    flaky: Tuple[str, ...] = ()  # failed once, passed on the retry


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


class Worker:
    def __init__(self, deps: WorkDeps) -> None:
        self.d = deps

    def run(self, job_path: Path) -> int:
        job = load_job(job_path, self.d.cfg)
        started = self.d.clock()
        watch = watch_for(self.d, job)
        try:
            out = self._execute(job, watch)
        except Exception as exc:  # the worker must always write a result and free the lock
            self.d.log.write("alert", "worker_fault", job.batch_id, type(exc).__name__)
            out = Outcome(EXIT_FAULT)
        out = settle(out, watch.slept_s, EXIT_FAULT)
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
        venv_bin = os.path.dirname(self.d.cfg.python)
        if venv_bin:  # sshd's bare PATH lacks the venv tools (ruff) the suite shells out to
            rest = [p for p in env.get("PATH", "").split(os.pathsep) if p and p != venv_bin]
            env["PATH"] = os.pathsep.join([venv_bin, *rest])
        return env

    def _argvs(self, job: Job, readers: Optional[List[str]] = None) -> List[List[str]]:
        cfg = self.d.cfg
        failing = job.kind == "failing"
        targets = split_ids(job.tests)[0] if failing else (readers or list(cfg.suite_paths))
        if not targets:  # check ids only: empty pytest targets would run all of tests/
            return []
        return build_passes(cfg.python, targets, cfg.suite_workers, failing)

    def _keep_awake(self) -> None:
        try:
            self.d.spawn(["caffeinate", "-i", "-w", str(self.d.pid)], None, self._env(), None)
        except OSError:
            return

    def _execute(self, job: Job, watch: SuspendWatch) -> Outcome:
        d, run_dir = self.d, self.d.cfg.run_dir(job.batch_id)
        log_path = run_dir / self._names(job)[1]
        self._keep_awake()
        env = PassEnv(
            start=lambda argv: d.spawn(argv, job.worktree, self._env(), log_path),
            kill=self._kill,
            renew=lambda: d.lock.renew(job.batch_id, job.nonce, d.cfg.lease_s),
            clock=watch.clock, sleep=watch.sleep, cancelled=d.cancelled,
            budget_s=d.cfg.suite_timeout_s, renew_s=d.cfg.renew_s, log_path=log_path,
            fault_exit=EXIT_FAULT,
            note=lambda m: d.log.write("alert", "suite_pass", job.batch_id, m))
        docs = self._docs_readers(job, env)
        t0 = env.clock()  # the checks and the suite share one suite_timeout_s
        pre = self._checks(job, env, t0)
        if pre is not None:
            stopped = self._stop_outcome(pre.stop, pre.offsets)
            if stopped:
                return stopped
            if pre.infra:
                self._note(env, "ci checks: infra fault, suite skipped")
                return Outcome(EXIT_FAULT, infra_fault=True, offsets=pre.offsets)
            if pre.exit != 0:
                self._note(env, f"ci checks: red (exit {pre.exit}), suite skipped")
                return Outcome(1, offsets=pre.offsets)
        out = self._suite(job, env, t0, docs, pre)
        run = RetryRun(d, job, self._env(), watch.slept_s)
        stop, out = retry_once(run, out, env, t0)
        return self._stop_outcome(stop, out.offsets) or out

    def _stop_outcome(self, stop: Optional[str],
                      offsets: Tuple[int, ...]) -> Optional[Outcome]:
        if stop == "cancel":
            return Outcome(EXIT_CANCEL, cancelled=True, offsets=offsets)
        if stop == "timeout":
            return Outcome(EXIT_TIMEOUT, timed_out=True, offsets=offsets)
        if stop == "lost":
            return Outcome(EXIT_LOST, lost=True, offsets=offsets)
        return None

    @staticmethod
    def _note(env: PassEnv, msg: str) -> None:
        with open(env.log_path, "a", encoding="utf-8") as fh:
            fh.write(msg + "\n")

    def _checks(self, job: Job, env: PassEnv, t0: float) -> Optional[ChecksResult]:
        """The CI checks pre-pass; None when off or a failing job names no check."""
        cfg = self.d.cfg
        only = split_ids(job.tests)[1] if job.kind == "failing" else []
        if only and not cfg.checks_script:
            self._note(env, "ci checks: job names check ids but checks_script is not set")
            return ChecksResult(None, 1, True, ())
        if not cfg.checks_script or (job.kind == "failing" and not only):
            return None
        self._note(env, f"ci checks: running {' '.join(only) or 'all'}")
        if not script_present(job.worktree, cfg.checks_script):
            return ChecksResult(None, 1, True, ())
        argv = checks_argv(cfg.python, job.worktree / cfg.checks_script, only)
        return run_checks(argv, env, t0)

    def _suite(self, job: Job, env: PassEnv, t0: float,
               docs: Tuple[List[str], Optional[List[str]]],
               pre: Optional[ChecksResult]) -> Outcome:
        changed, readers = docs
        before = pre.offsets if pre else ()
        renv = remaining_env(env, t0)
        if renv is None:
            return Outcome(EXIT_TIMEOUT, timed_out=True, offsets=before)
        argvs = self._argvs(job, readers)
        if not argvs:
            return Outcome(0, offsets=before)
        res = run_passes(argvs, renv)
        offsets = before + res.offsets
        return self._stop_outcome(res.stop, offsets) or Outcome(
            res.exit, offsets=offsets, changed=tuple(changed or ()), readers=tuple(readers or ()),
            codes=res.codes)

    def _docs_readers(self, job: Job, env: PassEnv) -> Tuple[List[str], Optional[List[str]]]:
        """(changed doc files, reader tests) when the batch is docs-only, else ([], None)."""
        d = self.d
        if job.kind != "start" or d.exec is None or not d.cfg.docs_only_readers:
            return [], None

        def note(msg: str) -> None:
            d.log.write("alert", "docs_only", job.batch_id, msg)

        changed = DocsOnly(d.exec, d.cfg, note).decide(job.worktree, job.sha)
        readers = reader_targets(job.worktree) if changed else None
        if not readers:
            return [], None
        self._note(env, f"docs readers mode: {len(changed or [])} doc file(s) changed, "
                        f"running {len(readers)} reader test file(s)")
        return list(changed or []), readers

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
        untrusted = out.lost or out.infra_fault
        failed = [] if untrusted or out.flaky else failed_tests(run_dir / log_name, out.offsets)
        body: Dict[str, Any] = {
            "version": 1, "batch_id": job.batch_id, "nonce": job.nonce, "sha": job.sha,
            "kind": job.kind, "exit": out.exit, "failed_tests": failed,
            "duration_s": int((self.d.clock() - started).total_seconds()) - out.slept_s,
            "timed_out": out.timed_out, "cancelled": out.cancelled, "lost": out.lost}
        body.update(fault_flags(out))
        stopped = out.timed_out or out.cancelled or untrusted or out.suspended
        body["failures_accounted"] = (out.exit == 1 and not stopped
                                      and accounted(run_dir / log_name, out.offsets, out.codes))
        if out.flaky:
            body["flaky_tests"] = list(out.flaky)
        if out.readers:
            body.update(docs_readers_run=True, changed_count=len(out.changed),
                        changed_files=list(out.changed[:50]), reader_files=list(out.readers))
        tmp = run_dir / (result_name + ".tmp")
        tmp.write_text(json.dumps(body, sort_keys=True), encoding="utf-8")
        os.replace(tmp, run_dir / result_name)
