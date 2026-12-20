"""Queue state store: one JSON file per repo, atomic writes, one flock per root (POSIX only).

All writes go through ``transaction``; there is no public ``save`` (no nested flock, no
self-deadlock). ``load`` takes no lock and never writes or creates directories, so it is safe on
a read-only rsync mirror.
"""
from __future__ import annotations

import fcntl
import json
import os
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterator, List, Optional

from claudekit.queue import checks
from claudekit.queue.schema import SchemaError, queue_from_dict, to_dict
from claudekit.queue.schema_types import Queue

TMP_MAX_AGE_S = 3600
LOCK_POLL_S = 0.02


class StoreError(Exception):
    def __init__(self, path: object, reason: str) -> None:
        super().__init__(f"{path}: {reason}")
        self.path = path
        self.reason = reason


class LockTimeout(Exception):
    pass


class Store:
    def __init__(self, root: Path, clock: Callable[[], datetime]) -> None:
        self.root = Path(root)
        self.clock = clock

    def path(self, repo: str) -> Path:
        if not checks.valid_repo(repo):
            raise StoreError(self.root, f"invalid repo name {repo!r}")
        return self.root / f"{repo}.json"

    def load(self, repo: str) -> Queue:
        path = self.path(repo)
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return Queue(repo=repo)
        except (OSError, UnicodeDecodeError) as exc:
            raise StoreError(path, f"unreadable: {exc}") from exc
        try:
            queue = queue_from_dict(json.loads(text))
        except json.JSONDecodeError as exc:
            raise StoreError(path, f"corrupt JSON: {exc}") from exc
        except SchemaError as exc:
            raise StoreError(path, f"invalid queue file: {exc.reason}") from exc
        if queue.repo != repo:
            raise StoreError(path, f"file is for repo {queue.repo!r}, expected {repo!r}")
        return queue

    def _write_unlocked(self, queue: Queue) -> None:
        path = self.path(queue.repo)
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}")
        try:
            with open(tmp, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(to_dict(queue), indent=1) + "\n")
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, path)
        except BaseException:
            try:
                tmp.unlink()
            except FileNotFoundError:
                pass
            raise

    @staticmethod
    def _acquire(fd: int, timeout: Optional[float]) -> None:
        if timeout is None:
            fcntl.flock(fd, fcntl.LOCK_EX)
            return
        deadline = time.monotonic() + timeout
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise LockTimeout(f"queue lock busy after {timeout}s") from None
                time.sleep(LOCK_POLL_S)

    @contextmanager
    def transaction(self, repo: str, timeout: Optional[float] = None) -> Iterator[Queue]:
        """Locked read-modify-write. Commits on normal exit; an exception writes nothing."""
        self.path(repo)
        self.root.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.root / ".lock", os.O_CREAT | os.O_RDWR, 0o600)
        try:
            self._acquire(fd, timeout)
            queue = self.load(repo)
            yield queue
            self._write_unlocked(queue)
        finally:
            os.close(fd)  # closing the descriptor releases the flock

    def repos(self) -> List[str]:
        if not self.root.is_dir():
            return []
        names = (p.stem for p in self.root.glob("*.json") if not p.name.startswith("."))
        return sorted(n for n in names if checks.valid_repo(n))

    def sweep_tmp(self) -> int:
        """Remove crashed-writer leftovers (*.tmp-*) older than one hour."""
        if not self.root.is_dir():
            return 0
        cutoff = self.clock().timestamp() - TMP_MAX_AGE_S
        removed = 0
        for path in self.root.glob("*.tmp-*"):
            try:
                if path.lstat().st_mtime < cutoff:
                    path.unlink()
                    removed += 1
            except FileNotFoundError:
                continue
        return removed
