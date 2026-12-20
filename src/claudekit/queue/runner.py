"""Pro runner verbs: ``start`` and ``failing`` share one launch flow; status/cancel live apart."""
from __future__ import annotations

import json
import os
import signal
from pathlib import Path
from typing import Any, Dict

from claudekit.queue import runner_status
from claudekit.queue.checks import iso_utc
from claudekit.queue.lock import Acquired, Identity, LockGuardTimeout, LockUnreadable
from claudekit.queue.runner_args import Command
from claudekit.queue.runner_git import GitError
from claudekit.queue.runner_status import META, RESULT, Deps, Reply, err, ok

_WORKER_ENV = ("PATH", "HOME", "LANG", "PYTHONPATH")


class Runner:
    def __init__(self, deps: Deps) -> None:
        self.d = deps

    def handle(self, cmd: Command) -> Reply:
        try:
            if cmd.verb == "status":
                return runner_status.status(self.d, cmd)
            if cmd.verb == "cancel":
                return runner_status.cancel(self.d, cmd)
            return self.launch(cmd, cmd.verb)
        except LockGuardTimeout:
            return err(4, "lock_guard_timeout")
        except LockUnreadable:
            return err(4, "lock_unreadable")

    # -- launch (start / failing) -------------------------------------------------------------
    def launch(self, cmd: Command, kind: str) -> Reply:
        acq = self._acquire(cmd, kind)
        if isinstance(acq, Reply):
            return acq
        if acq.alert:
            self.d.log.write("alert", "lock_takeover", cmd.batch_id, acq.alert)
        elif acq.holder is not None:
            self.d.log.write("info", "reacquired_after_start_death", cmd.batch_id)
        run_dir = self.d.cfg.run_dir(cmd.batch_id)
        if kind == "start" and (run_dir / RESULT["start"]).exists():
            self.d.lock.release(cmd.batch_id, cmd.nonce or "")
            return err(2, "already_run")
        try:
            return self._run(cmd, kind)
        except GitError as exc:
            self.d.log.write("alert", exc.kind, cmd.batch_id, exc.detail)
            self.d.lock.release(cmd.batch_id, cmd.nonce or "")
            return err(4, exc.kind)
        except OSError as exc:
            self.d.log.write("alert", "launch_io_error", cmd.batch_id, type(exc).__name__)
            self.d.lock.release(cmd.batch_id, cmd.nonce or "")
            return err(4, "worktree_failed")

    def _acquire(self, cmd: Command, kind: str, retry: bool = True) -> Any:
        """An Acquired that may proceed, or the Reply to return at once."""
        acq = self.d.lock.acquire(cmd.batch_id, cmd.nonce or "", kind, self.d.pid, self.d.cfg.lease_s)
        if acq.status in ("acquired", "taken_over"):
            return acq
        if acq.status == "busy":
            return err(3, "busy", holder=self._holder(acq))
        if acq.status == "unreadable":
            return err(4, "lock_unreadable")
        if acq.status == "same":
            return ok(kind, state="running", already=True, batch_id=cmd.batch_id)
        return self._lost(cmd, kind, retry)

    def _lost(self, cmd: Command, kind: str, retry: bool) -> Any:
        """Worker died after handover. No respawn: a result means done, otherwise ``lost``."""
        has_result = (self.d.cfg.run_dir(cmd.batch_id) / RESULT[kind]).exists()
        if not has_result:
            return ok(kind, state="lost", already=True, batch_id=cmd.batch_id)
        self.d.lock.release(cmd.batch_id, cmd.nonce or "")
        if kind == "start":
            return err(2, "already_run")
        return self._acquire(cmd, kind, retry=False) if retry else err(4, "lock_unreadable")

    @staticmethod
    def _holder(acq: Acquired) -> Dict[str, Any]:
        lease = acq.holder
        if lease is None:
            return {}
        return {"batch_id": lease.batch_id, "lease_until": iso_utc(lease.lease_until)}

    def _run(self, cmd: Command, kind: str) -> Reply:
        sha = cmd.sha or ""
        self.d.git.reap(cmd.batch_id, self.d.clock().timestamp())
        mismatch = self._prepare(cmd, kind)
        if mismatch:
            self.d.lock.release(cmd.batch_id, cmd.nonce or "")
            return err(2, "sha_mismatch")
        run_dir = self.d.cfg.run_dir(cmd.batch_id)
        run_dir.mkdir(parents=True, exist_ok=True)
        if kind == "failing":
            for name in (RESULT["failing"], "failing.log"):
                (run_dir / name).unlink(missing_ok=True)
        self._write_run_files(cmd, kind, sha, run_dir)
        return self._spawn(cmd, kind, run_dir)

    def _prepare(self, cmd: Command, kind: str) -> bool:
        """Build or reuse the worktree. True means the fetched sha differs from the request."""
        git, tree = self.d.git, self.d.cfg.worktree(cmd.batch_id)
        if kind == "failing" and tree.exists() and git.head_sha(tree) == cmd.sha:
            git.scrub_worktree(tree)
            return False
        if git.fetch_batch(cmd.batch_id) != cmd.sha:
            return True
        git.remove_worktree(tree)
        git.add_worktree(tree, cmd.sha or "")
        return False

    def _write_run_files(self, cmd: Command, kind: str, sha: str, run_dir: Path) -> None:
        meta = {"batch_id": cmd.batch_id, "nonce": cmd.nonce, "sha": sha, "kind": kind}
        job = dict(meta, tests=list(cmd.tests))
        for name, body in ((META[kind], meta), ("job.json", job)):
            tmp = run_dir / (name + ".tmp")
            tmp.write_text(json.dumps(body, sort_keys=True), encoding="utf-8")
            os.replace(tmp, run_dir / name)

    def _worker_argv(self, run_dir: Path) -> list:
        argv = [self.d.executable, "-m", "claudekit.cli.main", "queue", "runner-work",
                "--job", str(run_dir / "job.json")]
        if self.d.config_path is not None:
            argv += ["--config", str(self.d.config_path)]
        return argv

    def _spawn(self, cmd: Command, kind: str, run_dir: Path) -> Reply:
        d, nonce = self.d, cmd.nonce or ""
        env = {k: d.environ[k] for k in _WORKER_ENV if k in d.environ}
        try:
            proc = d.spawn(self._worker_argv(run_dir), None, env, None)
        except OSError as exc:
            d.log.write("alert", "spawn_failed", cmd.batch_id, type(exc).__name__)
            d.lock.release(cmd.batch_id, nonce)
            return err(4, "spawn_failed")
        ident = Identity(proc.pid, proc.pid, d.proc_start(proc.pid))
        if not d.lock.handover(cmd.batch_id, nonce, ident):
            d.kill_group(ident.pgid, signal.SIGTERM)
            d.log.write("alert", "handover_lost", cmd.batch_id)
            return err(4, "spawn_failed")
        extra: Dict[str, Any] = {"tests": len(cmd.tests)} if kind == "failing" else {}
        return ok(kind, state="started", batch_id=cmd.batch_id, nonce=cmd.nonce, sha=cmd.sha,
                  **extra)

