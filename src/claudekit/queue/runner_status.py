"""Read-side verbs of the Pro runner (``status``, ``cancel``) plus the shared Reply/Deps types."""
from __future__ import annotations

import json
import signal
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional, Tuple

from claudekit.queue.checks import iso_utc
from claudekit.queue.lock import Lease, SuiteLock
from claudekit.queue.runner_args import Command
from claudekit.queue.runner_config import RunnerConfig
from claudekit.queue.runner_git import Git
from claudekit.queue.runner_log import RunnerLog
from claudekit.queue.runner_work import Spawn

META = {"start": "meta.json", "failing": "failing.meta.json"}
RESULT = {"start": "result.json", "failing": "failing.result.json"}


@dataclass(frozen=True)
class Reply:
    code: int
    body: Dict[str, Any]


@dataclass
class Deps:
    cfg: RunnerConfig
    lock: SuiteLock
    git: Git
    spawn: Spawn
    clock: Callable[[], datetime]
    log: RunnerLog
    config_path: Optional[Path]
    kill_group: Callable[[int, int], None]
    proc_start: Callable[[int], Optional[str]]
    executable: str = "python3"
    pid: int = 0
    environ: Mapping[str, str] = field(default_factory=dict)


def err(code: int, error: str, **extra: Any) -> Reply:
    body: Dict[str, Any] = {"ok": False, "error": error}
    body.update(extra)
    return Reply(code, body)


def ok(verb: str, **fields: Any) -> Reply:
    body: Dict[str, Any] = {"ok": True, "verb": verb}
    body.update(fields)
    return Reply(0, body)


def read_json(path: Path) -> Optional[Dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _run_state(deps: Deps, cmd: Command, kind: str, lease: Optional[Lease]) -> Optional[Dict[str, Any]]:
    run_dir = deps.cfg.run_dir(cmd.batch_id)
    meta = read_json(run_dir / META[kind])
    if meta is None:
        return None
    result = read_json(run_dir / RESULT[kind])
    if result is not None:
        state = "lost" if result.get("lost") else "done"
    elif (lease and (lease.batch_id, lease.kind, lease.nonce) == (cmd.batch_id, kind, meta.get("nonce"))
          and deps.lock.holder_alive(lease)):
        state = "running"
    else:
        state = "lost"
    return {"state": state, "nonce": meta.get("nonce"), "sha": meta.get("sha"), "result": result}


def status(deps: Deps, cmd: Command) -> Reply:
    lease = deps.lock.read()
    held = None
    if lease is not None:
        held = {"batch_id": lease.batch_id, "lease_until": iso_utc(lease.lease_until)}
    return ok("status", batch_id=cmd.batch_id, lock=held,
              suite=_run_state(deps, cmd, "start", lease),
              failing=_run_state(deps, cmd, "failing", lease))


def _not_signalled(reason: str, batch_id: str) -> Reply:
    return ok("cancel", batch_id=batch_id, state="not_signalled", reason=reason)


def _identity(deps: Deps, lease: Lease) -> Tuple[bool, str]:
    """(signal allowed, reason). The lease, not a bare pid, authorises a signal."""
    if lease.pgid is None or lease.proc_start is None or lease.pgid != lease.pid:
        return False, "no_identity"
    if not deps.lock.pid_alive(lease.pid):
        return False, "identity_mismatch"
    current = deps.proc_start(lease.pid)
    if current is None:
        return False, "no_identity"
    if current != lease.proc_start:
        return False, "identity_mismatch"
    return True, ""


def cancel(deps: Deps, cmd: Command) -> Reply:
    lease = deps.lock.read()
    if lease is None:
        return ok("cancel", batch_id=cmd.batch_id, state="idle")
    if lease.batch_id != cmd.batch_id or lease.host != deps.lock.host:
        return ok("cancel", batch_id=cmd.batch_id, state="not_running")
    if deps.clock() > lease.lease_until:
        return _not_signalled("lease_expired", cmd.batch_id)
    allowed, reason = _identity(deps, lease)
    if not allowed:
        if reason == "identity_mismatch":
            deps.log.write("alert", "cancel_identity_mismatch", cmd.batch_id, f"pid {lease.pid}")
        return _not_signalled(reason, cmd.batch_id)
    assert lease.pgid is not None
    deps.kill_group(lease.pgid, signal.SIGTERM)
    deps.log.write("info", "cancel_requested", cmd.batch_id, f"pgid {lease.pgid}")
    return ok("cancel", batch_id=cmd.batch_id, state="cancel_requested")
