"""The one ck-queue comment on a PR: its marker, texts and change digest."""
from __future__ import annotations

import hashlib
from datetime import datetime
from typing import List, Optional, Tuple

from claudekit.queue import batch as bt
from claudekit.queue import runner_args
from claudekit.queue.schema_types import Batch, Entry

MARKER = "<!-- ck-queue -->"


def _minutes(entry: Entry, batch: Batch, now: datetime) -> Optional[int]:
    start = bt.parse_iso(entry.ready_at)
    if start is None:
        return None
    end = bt.parse_iso(batch.finished_at) or now
    return max(0, int((end - start).total_seconds() // 60))


def _named(tests: List[str]) -> str:
    return ", ".join(f"`{t}`" for t in tests if runner_args.is_test_id(t))


def _digest(lines: List[str]) -> str:
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def _plain(lines: List[str]) -> Tuple[str, str]:
    return "\n".join(lines), _digest(lines)


def entry_body(entry: Entry, now: datetime, trunk: str) -> Tuple[str, str]:
    """(body, digest) for a PR outside any batch that waits for the owner: no time line."""
    if entry.failure_reason == "conflict":
        reason = f"Rebase needed: the PR conflicts with {trunk}."
        step = "Next: rebase and push; ck ship queues it again."
    else:
        reason = f"Held: not eligible ({entry.failure_reason})."
        step = "Next: fix the PR and push, or the owner decides with /queue in Claude Code."
    return _plain([MARKER, f"ck-queue: PR #{entry.pr} needs the owner", reason, step])


def resolved_body(entry: Entry) -> Tuple[str, str]:
    """(body, digest) replacing a stale "needs the owner" text once the PR is back."""
    return _plain([MARKER, f"ck-queue: PR #{entry.pr} is back in the queue",
                   f"State: {entry.state}.",
                   "Next: nothing; the queue tests it in the next batch."])


def comment_body(entry: Entry, batch: Batch, now: datetime) -> Tuple[str, str]:
    """(body, digest). The digest skips the minutes line so a ticking clock is not an edit."""
    members = ", ".join(f"#{m['pr']}" for m in batch.members)
    lines = [MARKER, f"**ck-queue** · batch `{batch.id}`", f"- Members: {members}",
             f"- Result: {batch.state}"]
    if entry.failed_tests:
        lines.append(f"- Failing test: `{entry.failed_tests[0]}`")
    if batch.state in ("would_land", "green", "landed"):
        waived = _named(batch.waived)
        if waived:
            lines.append(f"- Waived (quarantine list): {waived}")
        flaky = _named(batch.flaky)
        if flaky:
            lines.append(f"- Flaky (failed once, passed on retry): {flaky}")
    digest = _digest(lines)
    minutes = _minutes(entry, batch, now)
    if minutes is not None:
        lines.append(f"- Minutes from READY: {minutes}")
    return "\n".join(lines), digest
