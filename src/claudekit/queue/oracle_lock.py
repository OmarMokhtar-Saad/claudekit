"""Exclusive access to the dispatcher flock for owner writes, plus the append-only audit log."""
from __future__ import annotations

import fcntl
import json
import os
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Dict, Iterator

POLL_S = 0.5


class OracleBusy(Exception):
    """The dispatcher still holds its flock after the wait; the owner re-runs the command."""


@contextmanager
def exclusive(state_dir: Path, wait_s: float, sleep: Callable[[float], None],
              monotonic: Callable[[], float]) -> Iterator[None]:
    """Hold ``<state_dir>/.dispatch.lock`` (the file ``Dispatcher.tick`` locks) exclusively."""
    Path(state_dir).mkdir(parents=True, exist_ok=True)
    fd = os.open(Path(state_dir) / ".dispatch.lock", os.O_CREAT | os.O_RDWR, 0o600)
    try:
        deadline = monotonic() + wait_s
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if monotonic() >= deadline:
                    raise OracleBusy("dispatcher busy") from None
                sleep(POLL_S)
        yield
    finally:
        os.close(fd)


def audit(root: Path, record: Dict[str, Any]) -> bool:
    """Append one JSON line to ``<root>/audit.log``; never raises, returns whether it landed."""
    try:
        Path(root).mkdir(parents=True, exist_ok=True)
        line = (json.dumps(record, sort_keys=True) + "\n").encode("utf-8")
        fd = os.open(Path(root) / "audit.log", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.write(fd, line)
        finally:
            os.close(fd)
        return True
    except (OSError, TypeError, ValueError) as exc:
        print(f"oracle audit write failed: {type(exc).__name__}", file=sys.stderr)
        return False
