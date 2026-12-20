"""Crash-safe multi-writer inbox: writers ``drop`` files, one ingester drains them."""
from __future__ import annotations

import json
import os
import shutil
import stat
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional

from claudekit.queue import checks
from claudekit.queue.store import Store, StoreError

MAX_BYTES = 16384
KINDS = ("enqueue", "grant", "adopt")
KEEP_REJECTED = 200
TMP_MAX_AGE_S = 3600


class _Skip(Exception):
    """Another ingester already took this file."""


class _Reject(Exception):
    pass


class Inbox:
    def __init__(self, dir: Path, clock: Callable[[], datetime],
                 uuid_factory: Callable[[], Any]) -> None:
        self.dir = Path(dir)
        self.clock = clock
        self.uuid_factory = uuid_factory

    def drop(self, kind: str, payload: dict) -> Path:
        if kind not in KINDS:
            raise ValueError(f"unknown kind {kind!r}")
        if not isinstance(payload, dict):
            raise ValueError("payload must be a JSON object")
        data = json.dumps({"kind": kind, "payload": payload}).encode("utf-8")
        if len(data) > MAX_BYTES:
            raise ValueError(f"payload too large ({len(data)} > {MAX_BYTES} bytes)")
        self.dir.mkdir(parents=True, exist_ok=True)
        stamp = self.clock().strftime("%Y%m%dT%H%M%S%fZ")
        final = self.dir / f"{stamp}-{self.uuid_factory()}.json"
        tmp = final.with_name(final.name + ".tmp")
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, final)
        return final

    def ingest(self, store: Store, handlers: Mapping[str, Callable]) -> Dict[str, int]:
        store.sweep_tmp()
        self._sweep_tmp()
        counts = {"ingested": 0, "rejected": 0}
        if not self.dir.is_dir():
            return counts
        for path in sorted(self.dir.glob("*.json")):
            outcome = self._process(path, store, handlers)
            if outcome:
                counts[outcome] += 1
        return counts

    def _sweep_tmp(self) -> None:
        if not self.dir.is_dir():
            return
        cutoff = self.clock().timestamp() - TMP_MAX_AGE_S
        for path in self.dir.glob("*.json.tmp"):
            try:
                if path.lstat().st_mtime < cutoff:
                    path.unlink()
            except FileNotFoundError:
                continue

    def _read(self, path: Path) -> bytes:
        """Return the file bytes or raise _Skip (gone) / _Reject (hostile)."""
        try:
            mode = path.lstat()
        except FileNotFoundError:
            raise _Skip() from None
        if not stat.S_ISREG(mode.st_mode):
            raise _Reject("not a regular file")
        if mode.st_size > MAX_BYTES:
            raise _Reject(f"larger than {MAX_BYTES} bytes")
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            raise _Skip() from None
        except OSError as exc:
            raise _Reject(f"cannot open: {exc.strerror}") from exc
        with os.fdopen(fd, "rb") as fh:
            return fh.read(MAX_BYTES + 1)

    def _parse(self, data: bytes, handlers: Mapping[str, Callable]) -> tuple:
        if len(data) > MAX_BYTES:
            raise _Reject(f"larger than {MAX_BYTES} bytes")
        try:
            msg = json.loads(data.decode("utf-8"))
        except ValueError:
            raise _Reject("bad JSON") from None
        if not isinstance(msg, dict) or not isinstance(msg.get("payload"), dict):
            raise _Reject("not an object with a payload object")
        kind = msg.get("kind")
        if kind not in KINDS:
            raise _Reject(f"unknown kind {kind!r}")
        handler = handlers.get(kind)
        if handler is None:
            raise _Reject(f"no handler for {kind}")
        repo = msg["payload"].get("repo")
        if not checks.valid_repo(repo):
            raise _Reject("payload.repo is not a valid repo name")
        return handler, msg["payload"], repo

    def _process(self, path: Path, store: Store, handlers: Mapping[str, Callable]) -> Optional[str]:
        try:
            handler, payload, repo = self._parse(self._read(path), handlers)
            with store.transaction(repo) as queue:
                self._apply(path, handler, queue, payload, store.clock())
        except (_Skip, StoreError):
            # Corrupt state for this repo: leave the file queued, keep draining other repos.
            return None
        except _Reject as exc:
            return "rejected" if self._reject(path, str(exc)) else None
        return "ingested"

    @staticmethod
    def _apply(path: Path, handler: Callable, queue: Any, payload: dict, now: datetime) -> None:
        """Inside the lock: re-check the file, run the handler, then unlink (we took it)."""
        try:
            path.lstat()
        except FileNotFoundError:
            raise _Skip() from None
        try:
            handler(queue, payload, now)
        except Exception as exc:  # noqa: BLE001 - any handler failure rejects the file
            raise _Reject(f"handler: {exc}") from exc
        try:
            path.unlink()
        except FileNotFoundError:
            raise _Skip() from None

    def _reject(self, path: Path, reason: str) -> bool:
        rejected = self.dir / "rejected"
        rejected.mkdir(parents=True, exist_ok=True)
        try:
            os.replace(path, rejected / path.name)
        except FileNotFoundError:
            return False
        why = rejected / (path.name + ".why")
        why.write_text("reason: " + checks.clean_text(reason, 200) + "\n", encoding="utf-8")
        self._trim_rejected(rejected)
        return True

    @staticmethod
    def _trim_rejected(rejected: Path) -> None:
        items = sorted(p for p in rejected.iterdir() if not p.name.endswith(".why"))
        for old in items[:-KEEP_REJECTED]:
            if old.is_dir() and not old.is_symlink():
                shutil.rmtree(old, ignore_errors=True)
            else:
                old.unlink()
            try:
                (rejected / (old.name + ".why")).unlink()
            except FileNotFoundError:
                pass
