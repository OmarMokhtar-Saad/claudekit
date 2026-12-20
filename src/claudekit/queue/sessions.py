"""Machine-local session files and the adopt file (no lock; atomic os.replace writes).

Note for S8: `queue-events` also writes `last_event_id` into the session file. It must do that
through `SessionStore.update_fields` (re-read just before replace) and never through `save`.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import asdict, dataclass, fields, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from claudekit.queue import checks
from claudekit.queue.workid import valid_work_id

ADOPT_TTL_S = 86400
SESSION_TTL_S = 14 * 86400
LEFTOVER_TTL_S = 3600
SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_ISO = "%Y-%m-%dT%H:%M:%SZ"


@dataclass
class SessionRecord:
    work_id: str
    repo: str
    machine: str
    started: str
    last_event_id: int = 0
    title: str = ""
    title_emitted: bool = False
    followed_by: Optional[str] = None
    followed_seen: Optional[str] = None


def default_root() -> Path:
    return Path(os.path.expanduser("~/.claude/queue-local"))


def _check_id(session_id: str) -> None:
    if not isinstance(session_id, str) or SESSION_ID_RE.fullmatch(session_id) is None:
        raise ValueError("invalid session id")


def _write_atomic(path: Path, data: dict) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.parent / f".{path.stem}.{os.getpid()}.tmp"
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.chmod(str(tmp), 0o600)
    os.replace(str(tmp), str(path))


def _parse(raw: object) -> Optional[SessionRecord]:
    if not isinstance(raw, dict):
        return None
    types = {"work_id": str, "repo": str, "machine": str, "started": str, "title": str}
    for key, typ in types.items():
        if key == "title" and key not in raw:
            continue
        if not isinstance(raw.get(key), typ):
            return None
    last = raw.get("last_event_id", 0)
    emitted = raw.get("title_emitted", False)
    follower = raw.get("followed_by")
    if isinstance(last, bool) or not isinstance(last, int) or not isinstance(emitted, bool):
        return None
    if follower is not None and not isinstance(follower, str):
        return None
    names = {f.name for f in fields(SessionRecord)}
    rec = SessionRecord(**{k: v for k, v in raw.items() if k in names})
    seen = rec.followed_seen
    if not isinstance(seen, str) or SESSION_ID_RE.fullmatch(seen) is None:
        rec.followed_seen = None
    return rec


def adopt_key(cwd: str) -> str:
    real = os.path.realpath(cwd).encode("utf-8")
    return hashlib.sha1(real, usedforsecurity=False).hexdigest()[:12]


def write_adopt(root: Path, cwd: str, work_id: str, now: datetime) -> Path:
    path = Path(root) / "adopt" / (adopt_key(cwd) + ".json")
    _write_atomic(path, {"work_id": work_id, "written_at": checks.iso_utc(now)})
    return path


class SessionStore:
    def __init__(self, root: Path, clock: Callable[[], datetime]) -> None:
        self.root = Path(root)
        self.clock = clock

    def _path(self, session_id: str) -> Path:
        _check_id(session_id)
        return self.root / "sessions" / (session_id + ".json")

    def load(self, session_id: str) -> Optional[SessionRecord]:
        path = self._path(session_id)
        try:
            return _parse(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return None

    def save(self, session_id: str, rec: SessionRecord) -> None:
        _write_atomic(self._path(session_id), asdict(rec))

    def upsert(self, session_id: str, rec: SessionRecord) -> None:
        """Save, keeping followed_by, followed_seen and last_event_id from the file."""
        current = self.load(session_id)
        if current is not None:
            rec = replace(rec, followed_by=current.followed_by,
                          followed_seen=current.followed_seen,
                          last_event_id=current.last_event_id)
        self.save(session_id, rec)

    def update_fields(self, session_id: str, **changes: Any) -> bool:
        current = self.load(session_id)
        if current is None:
            return False
        self.save(session_id, replace(current, **changes))
        return True

    def mark_followed(self, work_id: str, new_session_id: str) -> int:
        count = 0
        for path in sorted((self.root / "sessions").glob("*.json")):
            if path.stem == new_session_id or SESSION_ID_RE.fullmatch(path.stem) is None:
                continue
            rec = self.load(path.stem)
            if rec is None or rec.work_id != work_id or rec.followed_by == new_session_id:
                continue
            if self.update_fields(path.stem, followed_by=new_session_id):
                count += 1
        return count

    def claim_adopt(self, cwd: str) -> Optional[str]:
        path = self.root / "adopt" / (adopt_key(cwd) + ".json")
        taken = path.with_name(f"{path.name}.taken.{os.getpid()}")
        try:
            os.replace(str(path), str(taken))
        except OSError:
            return None
        try:
            raw = json.loads(taken.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = None
        finally:
            try:
                taken.unlink()
            except OSError:  # silent-ok: best-effort; sweep() removes stale .taken files
                pass
        return self._adopted_id(raw)

    def _adopted_id(self, raw: object) -> Optional[str]:
        if not isinstance(raw, dict) or not valid_work_id(raw.get("work_id")):
            return None
        try:
            written = datetime.strptime(str(raw.get("written_at")), _ISO)
        except ValueError:
            return None
        age = (self.clock() - written.replace(tzinfo=timezone.utc)).total_seconds()
        return str(raw["work_id"]) if 0 <= age < ADOPT_TTL_S else None

    def sweep(self) -> None:
        now = self.clock().timestamp()
        for sub, limit, inclusive in (("sessions", SESSION_TTL_S, False),
                                      ("adopt", ADOPT_TTL_S, True)):
            for path in self._listing(sub):
                age = now - self._mtime(path)
                name = path.name
                if name.endswith(".json"):
                    stale = age >= limit if inclusive else age > limit
                else:
                    stale = (name.endswith(".tmp") or ".json.taken." in name) \
                        and age > LEFTOVER_TTL_S
                if stale:
                    self._unlink(path)

    def _listing(self, sub: str) -> list:
        try:
            return list((self.root / sub).iterdir())
        except OSError:
            return []

    @staticmethod
    def _mtime(path: Path) -> float:
        try:
            return path.stat().st_mtime
        except OSError:
            return float("inf")

    @staticmethod
    def _unlink(path: Path) -> None:
        try:
            path.unlink()
        except OSError:  # silent-ok: sweep cleanup is best-effort; the next sweep retries
            pass
