"""Flaky-test quarantine policy: read the owner's list, waive only listed failures. Fails closed."""
from __future__ import annotations

import errno
import json
import os
import re
import stat
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Optional, Tuple, Union

from claudekit.queue.runner_args import is_test_id

MAX_ENTRIES = 5
MAX_DAYS = 14
BLOCKERS = ("timed_out", "cancelled", "lost", "infra_fault", "suspended")

_MAX_BYTES = 64 * 1024
_MAX_REASON = 200
_KEYS = frozenset(("test", "reason", "added", "expires"))
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


@dataclass(frozen=True)
class Listing:
    active: FrozenSet[str]
    entries: Tuple[Dict[str, str], ...]
    error: Optional[str]


class _Refused(Exception):
    """Carries a fixed error code, never text from the file."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _read(path: Union[str, Path]) -> Optional[bytes]:
    """None when the file is missing. Every check is on the fd that is then read."""
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK  # NONBLOCK: a FIFO must not hang the tick
    try:
        fd = os.open(path, flags)
    except FileNotFoundError:
        return None
    except OSError as exc:
        if exc.errno in (errno.EACCES, errno.EPERM):
            raise _Refused("bad_mode") from None
        raise _Refused("not_regular") from None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise _Refused("not_regular")
        if info.st_uid != os.geteuid():
            raise _Refused("bad_owner")
        if info.st_mode & 0o022:
            raise _Refused("bad_mode")
        data = b""
        while len(data) <= _MAX_BYTES:
            chunk = os.read(fd, _MAX_BYTES + 1 - len(data))
            if not chunk:
                return data
            data += chunk
        raise _Refused("too_large")
    except OSError:
        raise _Refused("not_regular") from None
    finally:
        os.close(fd)


def _raw_entries(data: bytes, repo: str) -> List[Any]:
    try:
        doc = json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):
        raise _Refused("bad_json") from None
    if not isinstance(doc, dict):
        raise _Refused("bad_json")
    version = doc.get("version")
    if type(version) is not int or version != 1:  # bool is an int subclass
        raise _Refused("bad_version")
    repos = doc.get("repos")
    if not isinstance(repos, dict):
        raise _Refused("bad_json")
    entries = repos.get(repo, [])
    if not isinstance(entries, list):
        raise _Refused("bad_json")
    return entries


def _day(text: str) -> date:
    if _DATE.fullmatch(text) is None:
        raise ValueError("date")
    return date.fromisoformat(text)


def _window(entry: Any) -> Optional[Tuple[date, date]]:
    """(added, expires) of a valid entry, else None."""
    if not isinstance(entry, dict) or set(entry) != _KEYS:
        return None
    if not all(isinstance(value, str) for value in entry.values()):
        return None
    test, reason = entry["test"], entry["reason"]
    if not (is_test_id(test) and test.startswith("tests/") and "::" in test):
        return None
    if not 0 < len(reason) <= _MAX_REASON or not all(0x20 <= ord(c) <= 0x7E for c in reason):
        return None
    try:
        added, expires = _day(entry["added"]), _day(entry["expires"])
    except ValueError:
        return None
    if not 0 <= (expires - added).days <= MAX_DAYS:
        return None
    return added, expires


def load(path: Union[str, Path], repo: str, today: date) -> Listing:
    """``today`` is a UTC ``date``. Any fault ignores the whole repo list and sets ``error``.

    ``bad_entry:<n>`` counts entries from 0. Expired and future entries are valid but not active.
    """
    try:
        data = _read(path)
        if data is None:
            return Listing(frozenset(), (), None)
        raw = _raw_entries(data, repo)
        if len(raw) > MAX_ENTRIES:
            raise _Refused("over_cap")
        seen: Dict[str, bool] = {}
        for index, entry in enumerate(raw):
            window = _window(entry)
            if window is None or entry["test"] in seen:
                raise _Refused(f"bad_entry:{index}")
            seen[entry["test"]] = window[0] <= today <= window[1]
    except _Refused as exc:
        return Listing(frozenset(), (), exc.code)
    active = frozenset(test for test, live in seen.items() if live)
    return Listing(active, tuple(dict(entry) for entry in raw), None)


def apply(result: Dict[str, Any], active: FrozenSet[str]) -> Dict[str, Any]:
    """Drop quarantined ids from a fully accounted red result; green only if nothing else failed."""
    result = {k: v for k, v in result.items() if k not in ("quarantined_failed", "raw_exit")}
    failed = result.get("failed_tests")
    if not (active and result.get("exit") == 1
            and result.get("failures_accounted") is True
            and not any(result.get(f) for f in BLOCKERS)
            and isinstance(failed, list) and failed and all(isinstance(t, str) for t in failed)):
        return result
    hit = [t for t in failed if t in active]  # exact node id, no prefixes or globs
    if not hit:
        return result
    blocking = [t for t in failed if t not in active]
    out = dict(result, failed_tests=blocking, quarantined_failed=hit)
    if not blocking:
        out.update(exit=0, raw_exit=1)
    return out
