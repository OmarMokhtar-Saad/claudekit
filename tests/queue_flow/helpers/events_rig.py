"""Rig for the queue-events hook tests: config, queue, session record, subprocess runner."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import List, Mapping, Optional, Sequence, Tuple, Union

from claudekit.queue import checks
from claudekit.queue.schema_types import Entry, Event
from claudekit.queue.sessions import SessionRecord, SessionStore
from claudekit.queue.store import Store
from tests.queue_flow.helpers.fakes import NOW, FixedClock, make_entry
from tests.queue_flow.helpers.ship_fakes import FakeRun, ok

HOOK = Path(__file__).resolve().parents[3] / ".claude" / "hooks" / "queue-events.py"
SID = "sess-1"


@dataclass
class Rig:
    home: Path
    config: Path
    local_root: Path
    store: Store
    log: Path

    @property
    def inbox(self) -> Path:
        return self.home / ".claude" / "queue" / "inbox"

    def inbox_files(self) -> List[Path]:
        return sorted(self.inbox.glob("*.json")) if self.inbox.is_dir() else []

    def session(self, session_id: str = SID) -> Optional[SessionRecord]:
        return SessionStore(self.local_root, FixedClock()).load(session_id)

    def log_text(self) -> str:
        return self.log.read_text(encoding="utf-8") if self.log.exists() else ""


def entry_with_events(pr: int, work_id: str, count: int, first_id: int = 1,
                      state: str = "queued") -> Tuple[Entry, int]:
    """An entry with `count` events numbered from first_id; returns it and the next free id."""
    entry = make_entry(pr=pr, work_id=work_id, state=state)
    for offset in range(count):
        entry.events.append(checks_event(first_id + offset, f"note {first_id + offset}", state))
    return entry, first_id + count


def checks_event(event_id: int, note: str, state: str = "queued"):
    return Event(id=event_id, at=checks.iso_utc(NOW), state=state, note=note)


def rig(tmp_path: Path, role: str = "air", trunk: Sequence[str] = ("demo",),
        entries: Optional[List[Entry]] = None, next_event_id: int = 1, repo: str = "demo",
        session_id: Optional[str] = SID, work_id: str = "w-a", last_event_id: int = 0,
        followed_by: Optional[str] = None, state_dir: bool = True,
        write_config: bool = True) -> Rig:
    home = tmp_path / "home"
    qdir = home / ".claude" / "queue"
    qdir.mkdir(parents=True, exist_ok=True)
    config = qdir / "config.json"
    if write_config:
        config.write_text(json.dumps({
            "role": role, "air_host": "air.example.invalid" if role == "pro" else None,
            "trunk": {name: "main" for name in trunk},
            "state_dir": str(qdir / "state"), "inbox_dir": str(qdir / "inbox"),
            "mirror_dir": str(qdir / "mirror")}), encoding="utf-8")
    read_dir = qdir / ("mirror" if role == "pro" else "state")
    if state_dir:
        (qdir / "state").mkdir(exist_ok=True)
    (qdir / "inbox").mkdir(exist_ok=True)
    store = Store(read_dir, FixedClock())
    if entries is not None:
        read_dir.mkdir(parents=True, exist_ok=True)
        with store.transaction(repo) as queue:
            queue.entries.extend(entries)
            queue.next_event_id = next_event_id
    local_root = home / ".claude" / "queue-local"
    if session_id is not None:
        SessionStore(local_root, FixedClock()).save(session_id, SessionRecord(
            work_id=work_id, repo=repo, machine="pro", started=checks.iso_utc(NOW),
            last_event_id=last_event_id, followed_by=followed_by))
    return Rig(home, config, local_root, store, tmp_path / "hooks.log")


def run_events_hook(tmp_path: Path, payload: Union[str, dict], profile: str = "standard",
                    env: Optional[Mapping[str, str]] = None) -> subprocess.CompletedProcess:
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    full = {k: v for k, v in os.environ.items() if k not in ("CK_WORK_ID", "CLAUDE_PROJECT_DIR")}
    full.update(HOME=str(home), LOG_FILE=str(tmp_path / "hooks.log"), ECC_HOOK_PROFILE=profile)
    full.update(env or {})
    stdin = payload if isinstance(payload, str) else json.dumps(payload)
    return subprocess.run([sys.executable, str(HOOK)], input=stdin, capture_output=True,
                          text=True, timeout=30, env=full, check=False)


def ssh_run() -> FakeRun:
    """A FakeRun that accepts the grant ssh call."""
    return FakeRun().on("ssh", answer=ok())


def context(out: str) -> str:
    data = json.loads(out)
    assert data["hookSpecificOutput"]["hookEventName"] == "UserPromptSubmit"
    return data["hookSpecificOutput"]["additionalContext"]
