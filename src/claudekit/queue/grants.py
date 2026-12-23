"""Owner grants (approve, drop, pause, resume): the one validation rule and the queue effects."""
from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional

from claudekit.queue import checks
from claudekit.queue.schema_types import TERMINAL, Entry, Queue
from claudekit.queue.sessions import SESSION_ID_RE
from claudekit.queue.workid import valid_work_id

VERBS = ("approve", "drop", "pause", "resume")
PR_VERBS = ("approve", "drop")
APPROVED_LABEL = "owner-approved"  # display only: anyone who can label the PR could add it
COMMENT_SESSION_PREFIX = "ghc-"  # a grant made from a GitHub comment, not typed by the owner
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def validate(payload: object) -> dict:
    """The one rule helper: a cleaned copy of a grant payload, or ValueError."""
    if not isinstance(payload, dict):
        raise ValueError("grant payload must be a JSON object")
    verb = payload.get("verb")
    if verb not in VERBS:
        raise ValueError("verb: need approve, drop, pause or resume")
    if not checks.valid_repo(payload.get("repo")):
        raise ValueError("repo: not a valid repo name")
    pr = payload.get("pr")
    if verb in PR_VERBS:
        if isinstance(pr, bool) or not isinstance(pr, int) or pr <= 0:
            raise ValueError("pr: need an int > 0")
    elif pr is not None:
        raise ValueError(f"pr: not allowed for {verb}")
    sha = payload.get("prompt_sha256")
    if not isinstance(sha, str) or _SHA256.match(sha) is None:
        raise ValueError("prompt_sha256: need 64 lowercase hex")
    session_id = payload.get("session_id")
    if not isinstance(session_id, str) or SESSION_ID_RE.fullmatch(session_id) is None:
        raise ValueError("session_id: invalid")
    work_id = payload.get("work_id")
    if work_id is not None and not valid_work_id(work_id):
        raise ValueError("work_id: invalid")
    return {"verb": verb, "repo": payload["repo"], "pr": pr, "prompt_sha256": sha,
            "session_id": session_id, "work_id": work_id}


def _live_entry(queue: Queue, pr: int) -> Entry:
    entry = next((e for e in queue.entries if e.pr == pr), None)
    if entry is None:
        raise ValueError("pr not in queue")
    if entry.state in TERMINAL:
        raise ValueError(f"pr is {entry.state}")
    return entry


def apply(queue: Queue, payload: dict, now: datetime) -> dict:
    fields = validate(payload)
    if fields["repo"] != queue.repo:
        raise ValueError("repo: does not match the queue")
    verb, tag = fields["verb"], fields["prompt_sha256"][:8]
    if verb in ("pause", "resume"):
        queue.paused = verb == "pause"
    elif verb == "approve":
        entry = _live_entry(queue, fields["pr"])
        if APPROVED_LABEL not in entry.labels:
            entry.labels.append(APPROVED_LABEL)
        if fields["session_id"].startswith(COMMENT_SESSION_PREFIX):
            note = f"approved by comment (grant {tag}); protected files need a typed /queue approve"
        else:
            entry.approved_sha = entry.head_sha
            note = f"owner approved {entry.head_sha[:7]} (grant {tag})"
        checks.append_event(queue, entry, entry.state, note, now)
    else:
        entry = _live_entry(queue, fields["pr"])
        checks.append_event(queue, entry, "removed", f"dropped by owner (grant {tag})", now)
        entry.position = entry.eta_s = entry.approved_sha = None
    return fields


class GrantLog:
    """Append-only JSON lines of every accepted grant."""

    def __init__(self, path: Path, clock: Callable[[], datetime]) -> None:
        self.path = Path(path)
        self.clock = clock

    def __call__(self, record: dict) -> None:
        line = json.dumps({"at": checks.iso_utc(self.clock()), **record}, sort_keys=True) + "\n"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(self.path), os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o644)
        try:
            os.write(fd, line.encode("utf-8"))
            os.fsync(fd)
        finally:
            os.close(fd)


def make_handler(log: Optional[Callable[[dict], None]]) -> Callable[[Queue, dict, datetime], Any]:
    def handle(queue: Queue, payload: dict, now: datetime) -> None:
        fields = apply(queue, payload, now)
        if log is not None:
            log(fields)  # a failing log rejects the grant: no unlogged grant

    return handle
