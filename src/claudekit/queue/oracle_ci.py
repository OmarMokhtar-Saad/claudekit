"""Oracle CI cross-check stage: per-member CI of every decided batch (Decision 6, OD4)."""
from __future__ import annotations

from datetime import datetime
from typing import List, Optional, Sequence

from claudekit.queue import batch as bt
from claudekit.queue.checks import iso_utc
from claudekit.queue.dispatch_ports import ForgeError
from claudekit.queue.oracle_deps import OracleDeps
from claudekit.queue.oracle_enrol import Ctx
from claudekit.queue.oracle_store import Journal
from claudekit.queue.oracle_types import CI_RECHECK_S, CI_WAIT_S, MemberCi, OracleEntry

_DECIDED = ("match", "mismatch")


def aggregate(members: Sequence[str]) -> str:
    """failed > pending > unknown > ok; no members at all is unknown (never ok)."""
    for verdict in ("failed", "pending", "unknown"):
        if verdict in members:
            return verdict
    return "ok" if members else "unknown"


def _due(entry: OracleEntry, ctx: Ctx) -> bool:
    if entry.state not in _DECIDED or entry.ci_verdict != "pending":
        return False
    checked = bt.parse_iso(entry.ci_checked_at)
    return checked is None or (ctx.now - checked).total_seconds() >= CI_RECHECK_S


def _expired(entry: OracleEntry, ctx: Ctx, held_at: Optional[datetime] = None) -> bool:
    """6 h past the later of the decision and the last sighting of an Actions outage."""
    since = bt.parse_iso(entry.decided_at) or bt.parse_iso(entry.would_land_at)
    if since is not None and held_at is not None:
        since = max(since, held_at)
    return since is not None and (ctx.now - since).total_seconds() > CI_WAIT_S


def _settle(deps: OracleDeps, repo: str, entry: OracleEntry, ctx: Ctx) -> str:
    """``pending`` or final ``unknown``; while Actions is down the 6 h clock is held (CI hold)."""
    if not _expired(entry, ctx):
        return "pending"
    if deps.actions_down is None:
        return "unknown"
    if deps.actions_down():
        with deps.store.transaction(repo) as queue:
            queue.actions_down_at = iso_utc(ctx.now)
        return "pending"
    seen = bt.parse_iso(deps.store.load(repo).actions_down_at)
    return "unknown" if _expired(entry, ctx, seen) else "pending"


def _check(deps: OracleDeps, repo: str, entry: OracleEntry, ctx: Ctx) -> None:
    members: List[MemberCi] = []
    not_counted: List[str] = []
    for member in entry.members:
        facts = deps.ci.member_ci(ctx.slug, member["head_sha"])
        members.append(MemberCi(int(member["pr"]), member["head_sha"], facts.verdict,
                                list(facts.failed)))
        not_counted += [n for n in facts.not_counted if n not in not_counted]
    verdict = aggregate([m.verdict for m in members])
    entry.ci_members, entry.ci_not_counted = members, not_counted
    if verdict in ("pending", "unknown"):
        verdict = _settle(deps, repo, entry, ctx)
    entry.ci_verdict = verdict


def _one(deps: OracleDeps, repo: str, entry: OracleEntry, ctx: Ctx) -> None:
    entry.ci_checked_at = iso_utc(ctx.now)
    try:
        _check(deps, repo, entry, ctx)
    except ForgeError as exc:
        if exc.reason == "ci_forbidden":
            entry.ci_verdict, entry.note = "unknown", "oracle_ci_forbidden"
            ctx.notes.append("oracle_ci_forbidden")
        else:
            ctx.notes.append("oracle_ci_error")


def ci_stage(deps: OracleDeps, repo: str, journal: Journal, ctx: Ctx) -> None:
    """Re-check CI for due decided entries; ``ok``/``failed`` are final, the rest wait 6 h."""
    due = [e for e in journal.entries if _due(e, ctx)]
    for entry in due:
        _one(deps, repo, entry, ctx)
    if due:
        deps.journal.save(journal)
