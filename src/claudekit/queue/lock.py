"""Machine-wide suite lock (G-035): a JSON lease file whose every change runs under a short flock.

The flock guard (``<lock>.guard``) vanishes with its holder, so it cannot go stale; the lease
file is what other processes can read, take over (stale rule) or hand over to a worker.
"""
from __future__ import annotations

import fcntl
import json
import os
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Dict, Iterator, Optional

from claudekit.queue.checks import clean_text, iso_utc

KINDS = ("start", "failing")
_FMT = "%Y-%m-%dT%H:%M:%SZ"


class LockGuardTimeout(Exception):
    pass


class LockUnreadable(Exception):
    pass


@dataclass(frozen=True)
class Identity:
    pid: int
    pgid: int
    proc_start: Optional[str]


@dataclass(frozen=True)
class Lease:
    batch_id: str
    nonce: str
    kind: str
    host: str
    pid: int
    lease_until: datetime
    started_at: str
    pgid: Optional[int] = None
    proc_start: Optional[str] = None

    def to_json(self) -> str:
        data = asdict(self)
        data["lease_until"] = iso_utc(self.lease_until)
        data["version"] = 1
        return json.dumps(data, sort_keys=True)


@dataclass(frozen=True)
class Acquired:
    status: str  # acquired | same | lost | busy | taken_over | unreadable
    holder: Optional[Lease] = None
    alert: Optional[str] = None


def _opt(data: Dict[str, object], key: str, kind: type) -> object:
    value = data.get(key)
    if value is not None and (not isinstance(value, kind) or isinstance(value, bool)):
        raise ValueError(key)
    return value


def lease_from_json(text: str) -> Lease:
    data = json.loads(text)
    if not isinstance(data, dict) or data.get("version") != 1:
        raise ValueError("schema")
    for key in ("batch_id", "nonce", "host", "started_at"):
        if not isinstance(data.get(key), str):
            raise ValueError(key)
    pid = data.get("pid")
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 1:
        raise ValueError("pid")
    if data.get("kind") not in KINDS:
        raise ValueError("kind")
    until = datetime.strptime(str(data.get("lease_until")), _FMT).replace(tzinfo=timezone.utc)
    return Lease(batch_id=data["batch_id"], nonce=data["nonce"], kind=data["kind"],
                 host=data["host"], pid=pid, lease_until=until, started_at=data["started_at"],
                 pgid=_opt(data, "pgid", int), proc_start=_opt(data, "proc_start", str))  # type: ignore[arg-type]


class SuiteLock:
    def __init__(self, path: Path, clock: Callable[[], datetime], host: str,
                 pid_alive: Callable[[int], bool], proc_start: Callable[[int], Optional[str]],
                 *, stale_grace_s: int = 60, guard_timeout_s: float = 5.0) -> None:
        self.path = Path(path)
        self.guard_path = Path(str(path) + ".guard")
        self.clock, self.host = clock, host
        self.pid_alive, self.proc_start = pid_alive, proc_start
        self.stale_grace_s, self.guard_timeout_s = stale_grace_s, guard_timeout_s

    @contextmanager
    def _guard(self) -> Iterator[None]:
        self.guard_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(self.guard_path), os.O_RDWR | os.O_CREAT, 0o600)
        try:
            deadline = time.monotonic() + self.guard_timeout_s
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise LockGuardTimeout("suite lock guard busy") from None
                    time.sleep(0.01)
            yield
        finally:
            os.close(fd)  # closing the descriptor drops the flock

    def _load(self) -> Optional[Lease]:
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            raise LockUnreadable("lease unreadable") from None
        try:
            return lease_from_json(text)
        except (ValueError, TypeError):
            raise LockUnreadable("lease unreadable") from None

    def _write(self, lease: Lease) -> None:
        tmp = Path(str(self.path) + ".tmp")
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(lease.to_json())
        os.replace(tmp, self.path)

    def holder_alive(self, lease: Lease) -> bool:
        if not self.pid_alive(lease.pid):
            return False
        if lease.proc_start is None:
            return True
        current = self.proc_start(lease.pid)
        return current is None or current == lease.proc_start

    def read(self) -> Optional[Lease]:
        with self._guard():
            return self._load()

    def _new(self, batch_id: str, nonce: str, kind: str, pid: int, lease_s: int) -> Lease:
        now = self.clock()
        return Lease(batch_id=batch_id, nonce=nonce, kind=kind, host=self.host, pid=pid,
                     lease_until=now + timedelta(seconds=lease_s), started_at=iso_utc(now))

    def acquire(self, batch_id: str, nonce: str, kind: str, pid: int, lease_s: int) -> Acquired:
        with self._guard():
            try:
                holder = self._load()
            except LockUnreadable:
                return Acquired("unreadable")
            fresh = self._new(batch_id, nonce, kind, pid, lease_s)
            if holder is None:
                self._write(fresh)
                return Acquired("acquired")
            return self._contest(holder, fresh)

    def _contest(self, holder: Lease, fresh: Lease) -> Acquired:
        alive = self.holder_alive(holder)
        if (holder.batch_id, holder.nonce, holder.host) == (fresh.batch_id, fresh.nonce, self.host):
            if alive:
                return Acquired("same", holder)
            if holder.pgid is None:  # the start process died before handover: no worker existed
                self._write(fresh)
                return Acquired("acquired", holder)
            return Acquired("lost", holder)
        limit = holder.lease_until + timedelta(seconds=self.stale_grace_s)
        if self.clock() > limit and holder.host == self.host and not alive:
            self._write(fresh)
            return Acquired("taken_over", holder, self._alert(holder))
        return Acquired("busy", holder)

    @staticmethod
    def _alert(holder: Lease) -> str:
        text = (f"suite lock taken over: previous batch {holder.batch_id} pid {holder.pid} "
                f"lease_until {iso_utc(holder.lease_until)}")
        return clean_text(text, 200)

    def _mine(self, batch_id: str, nonce: str) -> Optional[Lease]:
        try:
            lease = self._load()
        except LockUnreadable:
            return None
        if lease and lease.batch_id == batch_id and lease.nonce == nonce:
            return lease
        return None

    def renew(self, batch_id: str, nonce: str, lease_s: int) -> bool:
        with self._guard():
            lease = self._mine(batch_id, nonce)
            if lease is None:
                return False
            until = self.clock() + timedelta(seconds=lease_s)
            self._write(replace(lease, lease_until=until))
            return True

    def handover(self, batch_id: str, nonce: str, ident: Identity) -> bool:
        with self._guard():
            lease = self._mine(batch_id, nonce)
            if lease is None:
                return False
            self._write(replace(lease, pid=ident.pid, pgid=ident.pgid, proc_start=ident.proc_start))
            return True

    def release(self, batch_id: str, nonce: str) -> bool:
        with self._guard():
            if self._mine(batch_id, nonce) is None:
                return False
            try:
                self.path.unlink()
            except FileNotFoundError:
                return False
            return True

