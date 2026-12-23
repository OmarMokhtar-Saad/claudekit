"""Oracle hold stage: poll the one running/yielding entry, yield to real work, decide verdicts."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional

from claudekit.queue import batch as bt
from claudekit.queue.bisect import Bisector
from claudekit.queue.checks import iso_utc
from claudekit.queue.dispatch_reconcile import Verdict, Waits, judge
from claudekit.queue.oracle_deps import OracleDeps
from claudekit.queue.oracle_enrol import Ctx
from claudekit.queue.oracle_store import Journal
from claudekit.queue.oracle_types import (
    CANCEL_RETRY_S,
    MAX_FREE_LOSSES,
    MAX_TIMEOUTS,
    MAX_TRIES,
    OracleEntry,
    classify,
)
from claudekit.queue.pro_client import ProUnreachable
from claudekit.queue.schema_types import Batch, Queue

HOLDING = ("running", "yielding")


def idle(snap: Queue, cap: int) -> bool:
    """No active batch, no bisect in flight, not paused and nothing ready to build."""
    return (bt.active_batch(snap) is None and not Bisector.pending(snap) and not snap.paused
            and not bt.select(snap, (), cap))


def holding(journal: Journal) -> Optional[OracleEntry]:
    return next((e for e in journal.entries if e.state in HOLDING), None)


def _synthetic(entry: OracleEntry) -> Batch:
    return Batch(id=entry.run_id or "", base_sha=entry.base_sha, staging_sha=entry.staging_sha,
                 members=entry.members, state="testing", nonce=entry.nonce or "",
                 started_at=entry.started_at or "", worktree="")


def _status(deps: OracleDeps, entry: OracleEntry) -> Optional[Dict[str, Any]]:
    try:
        reply: Dict[str, Any] = deps.pro.status(entry.run_id, entry.nonce)
        return reply
    except ProUnreachable:
        return None


def _cancel(deps: OracleDeps, run_id: Optional[str]) -> None:
    try:
        deps.pro.cancel(run_id)
    except ProUnreachable:
        pass


def _finish(entry: OracleEntry, state: str, now: datetime, result: Dict[str, Any]) -> None:
    entry.state, entry.decided_at, entry.cleaned = state, iso_utc(now), False
    entry.exit = result.get("exit")
    entry.cancel_sent_at = None
    raw = result.get("duration_s")
    started = bt.parse_iso(entry.started_at)
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        entry.duration_s = float(raw)
    elif started is not None:
        entry.duration_s = (now - started).total_seconds()
    tests = result.get("failed_tests")
    if isinstance(tests, list):
        entry.failed_tests = [str(t) for t in tests]


def _charge(entry: OracleEntry, label: str, now: datetime, result: Dict[str, Any]) -> None:
    entry.tries.append(label)
    entry.cancel_sent_at = None
    if entry.tries.count("timed_out") >= MAX_TIMEOUTS:
        entry.note = "suite_timeout"
        _finish(entry, "unresolved", now, result)
    elif len(entry.tries) >= MAX_TRIES:
        _finish(entry, "unresolved", now, result)
    else:
        entry.state = "pending"


def _wait(deps: OracleDeps, repo: str, entry: OracleEntry, ctx: Ctx) -> None:
    if entry.state == "running":
        if idle(deps.store.load(repo), deps.cap_for(repo)):
            return
        _cancel(deps, entry.run_id)
        entry.state, entry.yields = "yielding", entry.yields + 1
        entry.cancel_sent_at = iso_utc(ctx.now)
        ctx.notes.append(f"oracle_yield:{entry.parent_id}")
        return
    sent = bt.parse_iso(entry.cancel_sent_at)
    if sent is None or (ctx.now - sent).total_seconds() >= CANCEL_RETRY_S:
        _cancel(deps, entry.run_id)
        entry.cancel_sent_at = iso_utc(ctx.now)


def _green(entry: OracleEntry, ctx: Ctx, result: Dict[str, Any]) -> None:
    flaky = result.get("flaky_tests")
    retried = isinstance(flaky, list) and bool(flaky)
    if entry.confirming or retried:
        entry.flake = True
        ctx.notes.append(f"oracle_flake:{entry.parent_id}")
    if retried and entry.first_fail is None:
        entry.first_fail = {"run_id": entry.run_id, "exit": 1, "failed_tests": list(flaky or [])}
    _finish(entry, "match", ctx.now, result)


def _red(entry: OracleEntry, ctx: Ctx, result: Dict[str, Any]) -> None:
    if classify(result) == "infra":
        if entry.state == "yielding":
            entry.state, entry.cancel_sent_at = "pending", None
        else:
            _charge(entry, "timed_out" if result.get("timed_out") else "infra", ctx.now, result)
    elif entry.confirming:
        _finish(entry, "mismatch", ctx.now, result)
    else:
        tests = result.get("failed_tests")
        entry.first_fail = {"run_id": entry.run_id, "exit": result.get("exit"),
                            "failed_tests": list(tests) if isinstance(tests, list) else []}
        entry.confirming, entry.state, entry.cancel_sent_at = True, "pending", None


def _free_loss(entry: OracleEntry, verdict: Verdict, ctx: Ctx) -> bool:
    """An uncharged loss requeues free while the bound lasts; True when it did."""
    if verdict.charge:
        return False
    if entry.free_losses >= MAX_FREE_LOSSES:
        entry.note = "free_loss_cap"
        return False
    entry.free_losses += 1
    entry.state, entry.cancel_sent_at = "pending", None
    entry.note = verdict.why or "Pro unreachable"
    ctx.notes.append(f"oracle_free_loss:{entry.parent_id}")
    return True


def _lost(deps: OracleDeps, entry: OracleEntry, verdict: Verdict, ctx: Ctx) -> None:
    if entry.state == "yielding":
        entry.state, entry.cancel_sent_at = "pending", None
        return
    _cancel(deps, entry.run_id)
    if not _free_loss(entry, verdict, ctx):
        _charge(entry, "lost", ctx.now, {})


def _apply(deps: OracleDeps, repo: str, entry: OracleEntry, verdict: Verdict, ctx: Ctx) -> None:
    result = verdict.result or {}
    if verdict.kind == "wait":
        _wait(deps, repo, entry, ctx)
    elif verdict.kind == "green":
        _green(entry, ctx, result)
    elif verdict.kind == "red":
        _red(entry, ctx, result)
    else:
        _lost(deps, entry, verdict, ctx)


def poll(deps: OracleDeps, repo: str, journal: Journal, entry: OracleEntry, ctx: Ctx) -> None:
    """One status read for the holding entry, then the Decision 5 table keyed on its prior state."""
    waits = Waits(deps.heartbeat_s, deps.unreachable_cap_s or deps.heartbeat_s)
    verdict = judge(_synthetic(entry), _status(deps, entry), entry.fresh_at, ctx.now, waits)
    if verdict.fresh:
        entry.fresh_at = iso_utc(ctx.now)
    _apply(deps, repo, entry, verdict, ctx)
    deps.journal.save(journal)
