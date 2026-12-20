"""Oracle start stage: pick the oldest pending entry when idle and start it on the Pro."""
from __future__ import annotations

from typing import Any, Callable, Dict, Optional

from claudekit.queue.checks import iso_utc
from claudekit.queue.dispatch_ports import ProPort
from claudekit.queue.oracle_deps import OracleDeps
from claudekit.queue.oracle_enrol import Ctx
from claudekit.queue.oracle_hold import holding, idle
from claudekit.queue.oracle_store import Journal
from claudekit.queue.oracle_types import (
    DETERMINISTIC_ERRORS,
    MAX_TRIES,
    NO_CHARGE_ERRORS,
    OracleEntry,
    oracle_id,
    run_nonce,
)
from claudekit.queue.pro_client import ProUnreachable
from claudekit.queue.staging_git import StagingGitError

STUCK_AFTER = 20
Handler = Callable[[OracleEntry, Dict[str, Any], str, Ctx], None]


def _consume(entry: OracleEntry, run_id: str) -> None:
    entry.attempts += 1
    entry.run_ids.append(run_id)
    entry.stuck = 0


def _adopt(entry: OracleEntry, reply: Dict[str, Any], run_id: str, ctx: Ctx) -> None:
    entry.nonce = run_nonce(entry.seed, entry.attempts)
    _consume(entry, run_id)
    entry.state, entry.run_id, entry.note = "running", run_id, ""
    entry.started_at = entry.fresh_at = iso_utc(ctx.now)
    entry.cancel_sent_at = None


def _no_charge(entry: OracleEntry, reply: Dict[str, Any], run_id: str, ctx: Ctx) -> None:
    entry.stuck += 1
    if reply.get("error") == "busy":
        entry.note = "oracle_busy"
        ctx.notes.append("oracle_busy")
    if entry.stuck >= STUCK_AFTER:
        ctx.notes.append(f"oracle_start_stuck:{entry.parent_id}")


def _busy(entry: OracleEntry, reply: Dict[str, Any], run_id: str, ctx: Ctx) -> None:
    holder = reply.get("holder")
    own = isinstance(holder, dict) and holder.get("batch_id") == run_id
    (_adopt if own else _no_charge)(entry, reply, run_id, ctx)


def _deterministic(entry: OracleEntry, reply: Dict[str, Any], run_id: str, ctx: Ctx) -> None:
    error = str(reply.get("error"))
    entry.state, entry.tries, entry.note = "unresolved", [f"deterministic:{error}"], error
    entry.decided_at, entry.cleaned = iso_utc(ctx.now), False


def _charged(entry: OracleEntry, reply: Dict[str, Any], run_id: str, ctx: Ctx) -> None:
    _consume(entry, run_id)
    entry.tries.append(str(reply.get("error")))
    if len(entry.tries) >= MAX_TRIES:
        entry.state, entry.decided_at, entry.cleaned = "unresolved", iso_utc(ctx.now), False


HANDLERS: Dict[str, Handler] = {
    "already_run": _adopt,
    "busy": _busy,
    **{name: _no_charge for name in NO_CHARGE_ERRORS},
    **{name: _deterministic for name in DETERMINISTIC_ERRORS},
}


def apply_start_reply(entry: OracleEntry, reply: Any, run_id: str, ctx: Ctx) -> None:
    """Decision 9: one table row per start error; anything unlisted is a charged infra try."""
    if not isinstance(reply, dict):
        reply = {"error": "bad_reply"}
    if reply.get("ok") is True:
        _adopt(entry, reply, run_id, ctx)
        return
    HANDLERS.get(str(reply.get("error")), _charged)(entry, reply, run_id, ctx)


def _pick(journal: Journal) -> Optional[OracleEntry]:
    pending = [e for e in journal.entries
               if e.state == "pending" and e.would_land_at >= journal.since]
    return min(pending, key=lambda e: (not e.confirming, e.would_land_at), default=None)


def _launch(deps: OracleDeps, git: Any, entry: OracleEntry, ctx: Ctx) -> None:
    pro: ProPort = deps.pro
    run_id = oracle_id(entry.parent_id, entry.attempts)
    nonce = run_nonce(entry.seed, entry.attempts)
    try:
        git.push_sha(entry.staging_sha, run_id)
        reply: Any = pro.start(run_id, entry.staging_sha, nonce)
    except (ProUnreachable, StagingGitError):
        reply = {"error": "lock_guard_timeout"}
    apply_start_reply(entry, reply, run_id, ctx)


def start_one(deps: OracleDeps, repo: str, journal: Journal, ctx: Ctx) -> None:
    """Start at most one entry, only when allowed, nothing holds the runner and the queue is idle."""
    if not ctx.allow_start or holding(journal) is not None:
        return
    entry = _pick(journal)
    if entry is None or not idle(deps.store.load(repo), deps.cap_for(repo)):
        return
    git = deps.git_for(repo)
    if not git.has_commit(entry.staging_sha):
        entry.state, entry.tries, entry.note = "unresolved", ["sha_missing"], "sha_missing"
        entry.decided_at, entry.cleaned = iso_utc(ctx.now), True
        ctx.notes.append(f"oracle_sha_missing:{entry.parent_id}")
    else:
        _launch(deps, git, entry, ctx)
    deps.journal.save(journal)
