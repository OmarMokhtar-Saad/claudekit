"""Append-only journal of quarantine list changes and waivers (JSON lines)."""
from __future__ import annotations

import hashlib
import json
import os
import stat
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from claudekit.queue.checks import iso_utc
from claudekit.queue.quarantine import Listing


def _digest(value: Any) -> str:
    text = json.dumps(value, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


_EMPTY = _digest([])


class QuarantineJournal:
    def __init__(self, path: Path, clock: Callable[[], datetime]) -> None:
        self.path, self.clock = Path(path), clock

    def _records(self) -> List[Dict[str, Any]]:
        """Every readable record in file order; an unreadable file or bad line is skipped."""
        try:
            fd = os.open(self.path, os.O_RDONLY | os.O_NONBLOCK)  # a FIFO must not hang
            with os.fdopen(fd, "rb") as fh:
                if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
                    return []
                lines = fh.read().split(b"\n")
        except OSError:
            return []
        out = []
        for line in lines:
            try:
                record = json.loads(line.decode("utf-8"))
            except (ValueError, RecursionError):
                continue
            if isinstance(record, dict):
                out.append(record)
        return out

    def _append(self, record: Dict[str, Any]) -> bool:
        data = (json.dumps(record, sort_keys=True) + "\n").encode("utf-8")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(self.path, os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_NONBLOCK, 0o600)
            try:
                info = os.fstat(fd)
                if not stat.S_ISREG(info.st_mode):
                    return False
                if info.st_size and os.pread(fd, 1, info.st_size - 1) != b"\n":
                    data = b"\n" + data  # a torn line must not swallow this record
                return os.write(fd, data) == len(data)
            finally:
                os.close(fd)
        except OSError:
            return False

    def last_digest(self, repo: str) -> Optional[str]:
        for record in reversed(self._records()):
            if record.get("kind") == "list_changed" and record.get("repo") == repo:
                return record.get("digest")
        return None

    def note_listing(self, repo: str, listing: Listing) -> bool:
        """Record a changed list; False when it changed and could not be recorded."""
        digest = _digest({"error": listing.error} if listing.error is not None
                         else list(listing.entries))
        if digest == (self.last_digest(repo) or _EMPTY):
            return True
        count = len(listing.entries)
        if not self._append({"kind": "list_changed", "at": iso_utc(self.clock()), "repo": repo,
                             "digest": digest, "count": count, "error": listing.error}):
            return False
        print(f"quarantine: {repo} list changed ({count} entries)")
        return True

    def record_hit(self, repo: str, batch_id: str, sha: str, section: str,
                   tests: Sequence[str]) -> bool:
        """True when the waiver is recorded or already was; False when the append failed."""
        key = {"kind": "hit", "repo": repo, "batch_id": batch_id, "sha": sha,
               "section": section, "tests": sorted(tests)}
        for record in self._records():
            if all(record.get(name) == value for name, value in key.items()):
                return True
        return self._append(dict(key, at=iso_utc(self.clock())))

    def recent_hits(self, repo: str, n: int = 10) -> List[Dict[str, Any]]:
        hits = [r for r in self._records() if r.get("kind") == "hit" and r.get("repo") == repo]
        return hits[-n:] if n > 0 else []
