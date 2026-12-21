"""Fakes for the Pro runner tests: no real git, suite, ssh, process or signal."""
from __future__ import annotations

import json
import signal
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple, Union

from claudekit.queue import runner_config
from claudekit.queue.lock import SuiteLock
from claudekit.queue.runner import Runner
from claudekit.queue.runner_git import ExecResult, Git
from claudekit.queue.runner_log import RunnerLog
from claudekit.queue.runner_status import Deps
from claudekit.queue.runner_work import Proc, WorkDeps

SHA, SHA2 = "a" * 40, "b" * 40
NONCE, NONCE2 = "c" * 32, "d" * 32
BATCH, BATCH2 = "b-20261220-abcdef", "b-20261220-123456"
T0 = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)
START_PID = 4000


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now = self.now + timedelta(seconds=seconds)


class PidTable:
    def __init__(self) -> None:
        self.live = {START_PID}
        self.start_times: Dict[int, Optional[str]] = {}

    def alive(self, pid: int) -> bool:
        return pid in self.live

    def start(self, pid: int) -> Optional[str]:
        return self.start_times.get(pid)


class FakeExec:
    """Scripted git: every call is recorded; ``worktree add`` creates the directory."""

    def __init__(self) -> None:
        self.calls: List[List[str]] = []
        self.fetch_sha, self.head_sha = SHA, SHA
        self.fail: Dict[str, int] = {}

    def __call__(self, argv: Sequence[str], cwd: Optional[Path], timeout: float) -> ExecResult:
        args = list(argv)
        self.calls.append(args)
        for word, code in self.fail.items():
            if word in args:
                return ExecResult(code, "", "scripted failure")
        if "FETCH_HEAD^{commit}" in args:
            return ExecResult(0, self.fetch_sha + "\n")
        if "HEAD^{commit}" in args:
            return ExecResult(0, self.head_sha + "\n")
        if args[3:5] == ["worktree", "add"]:
            Path(args[-2]).mkdir(parents=True, exist_ok=True)
        return ExecResult(0)

    def has(self, *words: str) -> bool:
        return any(all(w in c for w in words) for c in self.calls)


class FakeProcess(Proc):
    def __init__(self, pid: int, codes: Sequence[Optional[int]]) -> None:
        self.pid, self.codes = pid, list(codes)

    def poll(self) -> Optional[int]:
        return self.codes.pop(0) if len(self.codes) > 1 else self.codes[0]


class FakeSpawn:
    def __init__(self, pids: PidTable) -> None:
        self.pids, self.calls = pids, []
        self.next_pid = 5000
        self.queue: List[FakeProcess] = []
        self.procs: Dict[int, FakeProcess] = {}
        self.missing: Tuple[str, ...] = ()
        self.suite_log: Union[str, List[str]] = ""

    def __call__(self, argv, cwd, env, logfile) -> FakeProcess:
        self.calls.append({"argv": list(argv), "cwd": cwd, "env": dict(env), "logfile": logfile})
        if argv[0] in self.missing:
            raise FileNotFoundError(argv[0])
        pid, self.next_pid = self.next_pid, self.next_pid + 1
        proc = self.queue.pop(0) if self.queue else FakeProcess(pid, [None if argv[0] == "caffeinate" else 0])
        proc.pid = pid
        self.procs[pid] = proc
        self.pids.live.add(pid)
        self.pids.start_times[pid] = f"started-{pid}"
        if logfile is not None:
            text = self.suite_log
            if isinstance(text, list):
                text = text.pop(0) if text else ""
            with open(logfile, "a", encoding="utf-8") as fh:
                fh.write(text)
        return proc


class FakeKill:
    def __init__(self, spawn: FakeSpawn) -> None:
        self.spawn, self.calls, self.obey_term = spawn, [], True

    def __call__(self, pgid: int, sig: int) -> None:
        self.calls.append((pgid, sig))
        proc = self.spawn.procs.get(pgid)
        if proc is not None and (sig == signal.SIGKILL or self.obey_term):
            proc.codes = [-sig]


@dataclass
class Rig:
    cfg: runner_config.RunnerConfig
    clock: Clock
    pids: PidTable
    exec: FakeExec
    spawn: FakeSpawn
    kill: FakeKill
    lock: SuiteLock
    log: RunnerLog
    deps: Deps
    runner: Runner

    def make_lock(self, host: str = "pro") -> SuiteLock:
        c = self.cfg
        return SuiteLock(c.lock_path, self.clock, host, self.pids.alive, self.pids.start,
                         stale_grace_s=c.stale_grace_s)

    def work_deps(self, cancelled: Callable[[], bool] = lambda: False, git: bool = False) -> WorkDeps:
        return WorkDeps(cfg=self.cfg, lock=self.lock, clock=self.clock, sleep=self.clock.advance,
                        spawn=self.spawn, kill_group=self.kill, log=self.log, cancelled=cancelled,
                        environ={"PATH": "/bin", "HOME": "/h", "SSH_AUTH_SOCK": "x", "GH_TOKEN": "t"},
                        pid=START_PID, exec=self.exec if git else None)

    def run_dir(self, batch: str = BATCH) -> Path:
        return self.cfg.run_dir(batch)

    def write_job(self, kind: str = "start", tests: Sequence[str] = (), batch: str = BATCH) -> Path:
        path = self.run_dir(batch) / "job.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"batch_id": batch, "nonce": NONCE, "sha": SHA, "kind": kind,
                                    "tests": list(tests)}), encoding="utf-8")
        return path


def make_runner(tmp_path: Path, **over: object) -> Rig:
    cfg_file = tmp_path / "config.json"
    data = {"repo_dir": str(tmp_path / "repo"), "worktree_parent": str(tmp_path / "wt"),
            "root": str(tmp_path / "root")}
    data.update(over)
    cfg_file.write_text(json.dumps(data), encoding="utf-8")
    cfg = runner_config.load(cfg_file)
    clock, pids = Clock(), PidTable()
    spawn = FakeSpawn(pids)
    kill = FakeKill(spawn)
    git_exec = FakeExec()
    lock = SuiteLock(cfg.lock_path, clock, "pro", pids.alive, pids.start, stale_grace_s=cfg.stale_grace_s)
    log = RunnerLog(cfg.log_path, clock)
    (tmp_path / "wt").mkdir(exist_ok=True)
    deps = Deps(cfg=cfg, lock=lock, git=Git(git_exec, cfg), spawn=spawn, clock=clock, log=log,
                config_path=cfg_file, kill_group=kill, proc_start=pids.start, executable="py",
                pid=START_PID, environ={"PATH": "/bin", "HOME": "/h"})
    return Rig(cfg, clock, pids, git_exec, spawn, kill, lock, log, deps, Runner(deps))


def valid_cmds() -> Dict[str, str]:
    return {"start": f"start {BATCH} {SHA} {NONCE}", "status": f"status {BATCH}",
            "cancel": f"cancel {BATCH}",
            "failing": f"failing {BATCH} {SHA} {NONCE} tests/a.py::t tests/b.py"}
