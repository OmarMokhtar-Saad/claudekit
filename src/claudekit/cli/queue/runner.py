"""Forced-command entry and real wiring for the Pro runner.

This is the only module that touches ssh input, real processes, signals and the clock; everything
under ``claudekit/queue/`` takes injected dependencies.
"""
from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence

from claudekit.queue import runner_args, runner_config
from claudekit.queue.lock import SuiteLock
from claudekit.queue.runner import Runner
from claudekit.queue.runner_git import OUT_CAP, ExecResult, Git
from claudekit.queue.runner_log import RunnerLog
from claudekit.queue.runner_status import Deps, Reply
from claudekit.queue.runner_work import JobError, Proc, WorkDeps, Worker

_ENV_KEYS = ("PATH", "HOME", "LANG")
EXIT_TIMEOUT = 124


def _scrubbed_env() -> Dict[str, str]:
    env = {k: os.environ[k] for k in _ENV_KEYS if k in os.environ}
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def real_exec(argv: Sequence[str], cwd: Optional[Path], timeout: float) -> ExecResult:
    """Run an argv list (never a shell) in its own session; on timeout kill the group and reap."""
    proc = subprocess.Popen(list(argv), cwd=cwd, env=_scrubbed_env(), stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            start_new_session=True, shell=False)
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait()  # reap: a killed child nobody waits for stays a zombie
        for stream in (proc.stdout, proc.stderr):
            if stream is not None:
                stream.close()
        return ExecResult(EXIT_TIMEOUT, "", "timeout")
    return ExecResult(proc.returncode, out.decode("utf-8", "replace")[:OUT_CAP],
                      err.decode("utf-8", "replace")[:OUT_CAP])


class _Child(Proc):
    def __init__(self, popen: "subprocess.Popen[bytes]") -> None:
        self._popen = popen
        self.pid = popen.pid

    def poll(self) -> Optional[int]:
        return self._popen.poll()


def real_spawn(argv: Sequence[str], cwd: Optional[Path], env: Dict[str, str],
               logfile: Optional[Path]) -> Proc:
    """Detached child in its own session and group. Raises OSError when the binary is missing."""
    sink: Any = subprocess.DEVNULL
    handle = open(logfile, "ab") if logfile is not None else None
    if handle is not None:
        sink = handle
    try:
        popen = subprocess.Popen(list(argv), cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                 stdout=sink, stderr=subprocess.STDOUT if handle else sink,
                                 start_new_session=True, shell=False)
    finally:
        if handle is not None:
            handle.close()
    return _Child(popen)


def real_pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def proc_start(pid: int) -> Optional[str]:
    result = real_exec(["ps", "-o", "lstart=", "-p", str(pid)], None, 5.0)
    text = result.stdout.strip()
    return text if result.returncode == 0 and text else None


def kill_group(pgid: int, sig: int) -> None:
    if pgid <= 1:
        return
    try:
        os.killpg(pgid, sig)
    except ProcessLookupError:
        return


class CancelFlag:
    """Set from the SIGTERM handler; read by the worker loop."""

    def __init__(self) -> None:
        self.value = False

    def set(self, *_: Any) -> None:
        self.value = True

    def __call__(self) -> bool:
        return self.value


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _lock(cfg: runner_config.RunnerConfig) -> SuiteLock:
    return SuiteLock(cfg.lock_path, _now, socket.gethostname(), real_pid_alive, proc_start,
                     stale_grace_s=cfg.stale_grace_s)


def _deps(cfg: runner_config.RunnerConfig, config_path: Optional[Path],
          environ: Mapping[str, str]) -> Deps:
    return Deps(cfg=cfg, lock=_lock(cfg), git=Git(real_exec, cfg), spawn=real_spawn, clock=_now,
                log=RunnerLog(cfg.log_path, _now), config_path=config_path, kill_group=kill_group,
                proc_start=proc_start, executable=sys.executable, pid=os.getpid(), environ=environ)


def _emit(reply: Reply) -> int:
    sys.stdout.write(json.dumps(reply.body, sort_keys=True, ensure_ascii=True) + "\n")
    sys.stdout.flush()
    return reply.code


def _log_root(config_path: Optional[Path]) -> Path:
    try:
        return runner_config.load(config_path).root
    except Exception:  # best effort: only used to place the reject log line
        return Path(runner_config.DEFAULT_ROOT).expanduser()


def _best_effort_log(config_path: Optional[Path], level: str, event: str, detail: str) -> None:
    try:
        RunnerLog(_log_root(config_path) / "runner.log", _now).write(level, event, None, detail)
    except Exception:
        return


def entry(environ: Optional[Mapping[str, str]] = None, config: Optional[str] = None) -> int:
    """Forced-command entry. Never lets a traceback or hostile text reach ssh."""
    env = os.environ if environ is None else environ
    config_path = Path(config) if config else None
    try:
        return _entry(env, config_path)
    except Exception as exc:  # SystemExit and KeyboardInterrupt pass through
        sys.stderr.write(f"ck queue runner: fault ({type(exc).__name__})\n")
        _best_effort_log(config_path, "alert", "fault", type(exc).__name__)
        return 4


def _entry(env: Mapping[str, str], config_path: Optional[Path]) -> int:
    raw = env.get("SSH_ORIGINAL_COMMAND")
    try:
        cmd = runner_args.parse(raw)
    except runner_args.ArgError as exc:
        _best_effort_log(config_path, "reject", exc.reason, repr((raw or "")[:200]))
        sys.stderr.write(f"ck queue runner: rejected ({exc.reason})\n")
        return _emit(Reply(2, {"ok": False, "error": "bad_args", "reason": exc.reason}))
    try:
        cfg = runner_config.load(config_path)
    except runner_config.ConfigError:
        return _emit(Reply(4, {"ok": False, "error": "config"}))
    return _emit(Runner(_deps(cfg, config_path, env)).handle(cmd))


def run_work(job: str, config: Optional[str] = None) -> int:
    """Detached worker entry (``ck queue runner-work``); not reachable through ssh."""
    config_path = Path(config) if config else None
    try:
        cfg = runner_config.load(config_path)
        flag = CancelFlag()
        signal.signal(signal.SIGTERM, flag.set)
        deps = WorkDeps(cfg=cfg, lock=_lock(cfg), clock=_now, sleep=time.sleep, spawn=real_spawn,
                        kill_group=kill_group, log=RunnerLog(cfg.log_path, _now), cancelled=flag,
                        environ=os.environ, pid=os.getpid(), exec=real_exec)
        return Worker(deps).run(Path(job))
    except (JobError, runner_config.ConfigError) as exc:
        sys.stderr.write(f"ck queue runner-work: {type(exc).__name__}\n")
        return 2
    except Exception as exc:
        sys.stderr.write(f"ck queue runner-work: fault ({type(exc).__name__})\n")
        return 4


def run_cli(args: Any) -> int:
    if args.queue_cmd == "runner":
        return entry(None, args.config)
    return run_work(args.job, args.config)


__all__: List[str] = ["entry", "run_work", "run_cli", "real_exec", "real_spawn", "real_pid_alive",
                      "proc_start", "kill_group", "CancelFlag"]
