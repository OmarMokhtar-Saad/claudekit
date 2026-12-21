"""Oracle enrol stage: journal every ``would_land`` batch of this epoch once, and pin its sha."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, List

from claudekit.queue import batch as bt
from claudekit.queue.oracle_deps import OracleDeps
from claudekit.queue.oracle_store import Journal
from claudekit.queue.oracle_types import OracleEntry
from claudekit.queue.schema_types import Batch
from claudekit.queue.staging_git import StagingGitError


@dataclass
class Ctx:
    """Per-tick context shared by the oracle stages; ``notes`` is the tick report's list."""

    now: datetime
    notes: List[str] = field(default_factory=list)
    allow_start: bool = True
    slug: str = ""


def _entry(batch: Batch, **extra: Any) -> OracleEntry:
    return OracleEntry(
        parent_id=batch.id, staging_sha=batch.staging_sha, base_sha=batch.base_sha,
        members=[dict(m) for m in batch.members], seed=batch.nonce,
        would_land_at=batch.finished_at or "", **extra)


def _enrolled(git: Any, batch: Batch, ctx: Ctx) -> OracleEntry:
    if git.has_commit(batch.staging_sha):
        git.pin(batch.id, batch.staging_sha)
        return _entry(batch)
    ctx.notes.append(f"oracle_sha_missing:{batch.id}")
    return _entry(batch, state="unresolved", tries=["sha_missing"], cleaned=True,
                  decided_at=batch.finished_at, note="sha_missing")


def enrol(deps: OracleDeps, repo: str, journal: Journal, ctx: Ctx) -> None:
    """Runs even when no start is allowed. A failed pin leaves the batch for the next tick."""
    since = bt.parse_iso(journal.since)
    known = {e.parent_id for e in journal.entries}
    git = deps.git_for(repo)
    added = False
    for batch in deps.store.load(repo).batches:
        landed = bt.parse_iso(batch.finished_at)
        if batch.state != "would_land" or batch.id in known or landed is None:
            continue
        if since is None or landed < since:
            continue
        try:
            journal.entries.append(_enrolled(git, batch, ctx))
        except StagingGitError:
            ctx.notes.append(f"oracle_pin_failed:{batch.id}")
            continue
        added = True
    if added:
        deps.journal.save(journal)
