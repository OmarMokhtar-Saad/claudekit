"""Test slots: the worker holds one ``flock`` on a ``slot-*`` file while it runs tests.

Same protocol as the ``test-slot`` tool that sessions use, so a queue run counts as one
of the slots. No slot folder or no slot file = off.
"""
from __future__ import annotations

import fcntl
import json
import os
import secrets
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from claudekit.queue.runner_passes import PassEnv

HELD_VAR, DIR_VAR = "TEST_SLOT_HELD", "TEST_SLOT_DIR"
NICE = ("nice", "-n", "15")
WARN_AFTER_S = 1800

Held = Tuple[int, str]  # (locked descriptor, real path of the slot file)


def slot_files(slot_dir: str) -> List[Path]:
    if not slot_dir:  # Path("") is the current folder
        return []
    return sorted(p for p in Path(slot_dir).glob("slot-*") if p.is_file())


def _record() -> bytes:
    body = {"token": secrets.token_hex(16), "pid": os.getpid(), "cwd": os.getcwd(),
            "command": "ck queue runner-work", "started": time.time()}
    return (json.dumps(body) + "\n").encode("utf-8")


def try_take(slot_dir: str) -> Optional[Held]:
    """Lock the first free slot and write who holds it; None when none is free."""
    for path in slot_files(slot_dir):
        try:
            fd = os.open(str(path), os.O_RDWR)  # not inherited: a leaked child keeps no slot
        except OSError:
            continue
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            os.ftruncate(fd, 0)
            os.write(fd, _record())
        except OSError:
            os.close(fd)
            continue
        return fd, os.path.realpath(path)
    return None


def wait_for_slot(slot_dir: str, env: PassEnv) -> Tuple[Optional[str], Optional[Held]]:
    """(stop, held): stop is "cancel" or "lost"; (None, None) means the feature is off."""
    start = last = env.clock()
    warned = False
    while slot_files(slot_dir):
        held = try_take(slot_dir)
        if held:
            return None, held
        if env.cancelled():
            return "cancel", None
        now = env.clock()
        if now - last >= env.renew_s:
            if not env.renew():
                return "lost", None
            last = now
        if not warned and now - start >= WARN_AFTER_S:
            env.note("test slot: still waiting after 30 minutes")
            warned = True
        env.sleep(1)
    return None, None


def release(held: Optional[Held]) -> None:
    if held:
        os.close(held[0])  # closing the descriptor drops the flock


def child_env(slot_dir: str, held: Optional[Held]) -> Dict[str, str]:
    """The nesting marker, plus the folder ``test-slot`` must look in to accept it."""
    if not held:
        return {}
    token = json.loads(Path(held[1]).read_text(encoding="utf-8"))["token"]
    return {DIR_VAR: slot_dir, HELD_VAR: f"{held[1]}:{token}"}


def niced(spawn: Callable[..., Any], held: Optional[Held]) -> Callable[..., Any]:
    """Tests under a slot run at low priority; nice execs in place, so the pid stays."""
    if not held:
        return spawn
    return lambda argv, *rest: spawn([*NICE, *argv], *rest)
