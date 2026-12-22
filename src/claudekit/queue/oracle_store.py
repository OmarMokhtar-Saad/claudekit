"""Oracle journal store: one atomic, validated JSON file per repo under ``<root>``."""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from claudekit.queue import checks
from claudekit.queue.oracle_types import OracleEntry

MAX_FILE = 512 * 1024
VERSION = 1
_REPO = re.compile(r"[A-Za-z0-9._-]+")
_DECIDED = ("match", "mismatch")


class OracleStoreError(Exception):
    """The journal is unreadable or damaged; the oracle halts instead of resetting the count."""


@dataclass
class Journal:
    repo: str
    since: str
    version: int = VERSION
    entries: List[OracleEntry] = field(default_factory=list)
    restarts: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {"version": self.version, "repo": self.repo, "since": self.since,
                "entries": [e.to_dict() for e in self.entries], "restarts": self.restarts}

    @classmethod
    def from_dict(cls, raw: Any) -> "Journal":
        if not isinstance(raw, dict) or raw.get("version") != VERSION:
            raise ValueError("bad journal")
        if not isinstance(raw.get("repo"), str) or not isinstance(raw.get("since"), str):
            raise ValueError("bad journal")
        entries, restarts = raw.get("entries"), raw.get("restarts")
        if not isinstance(entries, list) or not isinstance(restarts, list):
            raise ValueError("bad journal")
        return cls(raw["repo"], raw["since"], VERSION,
                   [OracleEntry.from_dict(e) for e in entries], list(restarts))


class OracleStore:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def _path(self, repo: str) -> Path:
        if not isinstance(repo, str) or not _REPO.fullmatch(repo) or repo.startswith("."):
            raise OracleStoreError("bad repo name")
        return self.root / f"{repo}.json"

    def load(self, repo: str) -> Optional[Journal]:
        path = self._path(repo)
        try:
            if path.stat().st_size > MAX_FILE:
                raise OracleStoreError("journal too large")
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except OSError as exc:
            raise OracleStoreError("journal unreadable") from exc
        try:
            journal = Journal.from_dict(json.loads(text))
        except ValueError as exc:
            raise OracleStoreError("journal corrupt") from exc
        if journal.repo != repo:
            raise OracleStoreError("journal repo mismatch")
        return journal

    def save(self, journal: Journal) -> None:
        path = self._path(journal.repo)
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(journal.to_dict()), encoding="utf-8")
        os.replace(tmp, path)

    def ensure(self, repo: str, now: datetime) -> Journal:
        journal = self.load(repo)
        if journal is None:
            journal = Journal(repo, checks.iso_utc(now))
            self.save(journal)
        return journal

    def restart(self, repo: str, now: datetime, summary: Dict[str, Any], by: str) -> Journal:
        journal = self.ensure(repo, now)
        at = checks.iso_utc(now)
        journal.restarts.append(_row("restart", at, summary, by))
        journal.since = at
        self.save(journal)
        return journal

    def retry(self, repo: str, parent_id: str, now: datetime, by: str) -> bool:
        journal = self.load(repo)
        entry = next((e for e in (journal.entries if journal else [])
                      if e.parent_id == parent_id), None)
        if journal is None or entry is None:
            return False
        if entry.state == "unresolved":
            entry.state, entry.tries, entry.note, entry.free_losses = "pending", [], "", 0
        elif entry.state in _DECIDED and entry.ci_verdict == "unknown":
            entry.ci_verdict, entry.ci_checked_at = "pending", None
        else:
            return False
        journal.restarts.append(_row("retry", checks.iso_utc(now), {"reason": parent_id}, by))
        self.save(journal)
        return True


def _row(kind: str, at: str, summary: Dict[str, Any], by: str) -> Dict[str, Any]:
    return {"at": at, "kind": kind, "counted": int(summary.get("counted", 0)),
            "mismatches": int(summary.get("mismatches", 0)),
            "ci_failed": int(summary.get("ci_failed", 0)), "by": by,
            "reason": str(summary.get("reason", ""))}


def prune(journal: Journal, now: datetime, keep_days: int = 60) -> int:
    """Drop decided entries older than ``keep_days`` that lie before the current epoch."""
    cutoff = checks.iso_utc(now - timedelta(days=keep_days))
    keep = [e for e in journal.entries
            if e.state not in _DECIDED or e.would_land_at >= journal.since
            or (e.decided_at or e.would_land_at) >= cutoff]
    dropped = len(journal.entries) - len(keep)
    journal.entries = keep
    return dropped
