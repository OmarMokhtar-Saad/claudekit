"""How `ck ship` hands an enqueue payload to the Air queue: local inbox drop or ssh."""
from __future__ import annotations

import json
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, List, Optional, Protocol, Sequence

from claudekit.queue import checks, handlers
from claudekit.queue.config import Config
from claudekit.queue.inbox import Inbox
from claudekit.queue.runner_git import ExecResult
from claudekit.queue.schema_types import Queue

# argv list (never a shell), cwd, timeout seconds, stdin bytes. The one seam for S7 process I/O.
Run = Callable[[Sequence[str], Optional[Path], float, Optional[bytes]], ExecResult]

_HOST = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]{0,99}$")
_REMOTE_CK = re.compile(r"^[A-Za-z0-9._/~-]+$")
ERR_CAP = 300
COMMANDS = ("enqueue", "grant", "dry-run")
RETRY_EXITS = (124, 255)  # timeout, ssh connection failure
RETRY_SLEEP_S = 2.0


class TransportError(Exception):
    pass


class Transport(Protocol):
    def send(self, payload: dict) -> str:
        """Deliver the enqueue payload; return a short human note."""


class LocalDrop:
    """Role air: write the payload into this machine's inbox."""

    def __init__(self, inbox: Inbox, kind: str = "enqueue") -> None:
        self.inbox = inbox
        self.kind = kind

    def send(self, payload: dict) -> str:
        try:
            path = self.inbox.drop(self.kind, payload)
        except ValueError as exc:
            raise TransportError(checks.clean_text(str(exc), ERR_CAP)) from exc
        return path.name


class SshEnqueue:
    """Role pro: pipe the payload to `ck queue enqueue --json -` on the Air over ssh."""

    def __init__(self, run: Run, host: str, remote_ck: str = "ck", timeout: float = 30.0,
                 command: str = "enqueue", connect_timeout: int = 10,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        if command not in COMMANDS:
            raise TransportError(f"remote command {command!r} is not allowed")
        if not _HOST.match(host or ""):
            raise TransportError(f"air_host {host!r} is not a plain host name")
        if not _REMOTE_CK.match(remote_ck or "") or remote_ck.startswith("-"):
            raise TransportError(f"remote ck path {remote_ck!r} is not allowed")
        self.run = run
        self.host = host
        self.remote_ck = remote_ck
        self.timeout = timeout
        self.command = command
        self.connect_timeout = connect_timeout
        self.sleep = sleep

    def argv(self) -> List[str]:
        return ["ssh", "-o", "BatchMode=yes", "-o", f"ConnectTimeout={self.connect_timeout}",
                self.host, self.remote_ck, "queue", self.command, "--json", "-"]

    def send(self, payload: dict) -> str:
        data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        result = self.run(self.argv(), None, self.timeout, data)
        # only enqueue is safe to repeat: a same-head repeat is a no-op on the Air
        if self.command == "enqueue" and result.returncode in RETRY_EXITS:
            self.sleep(RETRY_SLEEP_S)
            result = self.run(self.argv(), None, self.timeout, data)
        if result.returncode != 0:
            detail = checks.clean_text(result.stderr or "", ERR_CAP)
            raise TransportError(f"ssh {self.command} failed (exit {result.returncode}): {detail}")
        return f"sent to {self.host}"


def validate_enqueue(payload: object, cfg: Config, now: datetime) -> dict:
    """The wire rules live in handlers.enqueue; run it on a throwaway queue."""
    if not isinstance(payload, dict):
        raise ValueError("payload must be a JSON object")
    repo = payload.get("repo")
    if not checks.valid_repo(repo) or repo not in cfg.trunk:
        raise ValueError("repo: not a configured repo")
    handlers.enqueue(Queue(repo=str(repo)), dict(payload), now)
    return payload


def make_transport(cfg: Config, run: Run, clock: Callable[[], datetime],
                   uuid_factory: Callable[[], Any], remote_ck: str = "ck") -> Transport:
    if cfg.role == "air":
        return LocalDrop(Inbox(cfg.inbox_dir, clock, uuid_factory))
    if not cfg.air_host:
        raise TransportError("air_host is not set in the queue config")
    return SshEnqueue(run, cfg.air_host, remote_ck)
