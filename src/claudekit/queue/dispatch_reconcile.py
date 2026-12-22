"""Reconcile the active batch with the Pro runner: green, red, lost or still running."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional

from claudekit.queue import batch as bt
from claudekit.queue.checks import iso_utc
from claudekit.queue.dispatch_ports import ProPort
from claudekit.queue.pro_client import ProUnreachable
from claudekit.queue.schema_types import Batch
from claudekit.queue.store import Store

LEASE_GRACE = timedelta(seconds=60)


@dataclass(frozen=True)
class Outcome:
    kind: str  # idle | running | green | red | lost
    batch_id: Optional[str] = None


@dataclass(frozen=True)
class Verdict:
    kind: str  # wait | green | red | lost
    fresh: bool = False  # a reply carrying our nonce arrived: the runner is reachable
    result: Optional[Dict[str, Any]] = None


def _silent(batch: Batch, reachable_at: Optional[str], now: datetime, heartbeat_s: int) -> bool:
    last = max(t for t in (bt.parse_iso(batch.started_at), bt.parse_iso(reachable_at)) if t)
    return (now - last).total_seconds() > heartbeat_s


def judge(batch: Batch, reply: Optional[Dict[str, Any]], reachable_at: Optional[str],
          now: datetime, heartbeat_s: int) -> Verdict:
    """Pure decision from one ``status`` reply (None = unreachable) and the clocks."""
    quiet = Verdict("lost" if _silent(batch, reachable_at, now, heartbeat_s) else "wait")
    if reply is None or reply.get("kind") == "error":
        return quiet
    if reply.get("kind") == "mismatch":
        return Verdict("lost")
    suite = reply.get("suite")
    if not isinstance(suite, dict):
        return quiet  # starting: no nonce to confirm, so no heartbeat refresh either
    if suite.get("nonce") != batch.nonce or suite.get("sha") != batch.staging_sha:
        return Verdict("lost")
    state = suite.get("state")
    if state == "lost":
        return Verdict("lost", True)
    if state == "done":
        raw = suite.get("result")
        result: Dict[str, Any] = raw if isinstance(raw, dict) else {}
        if result.get("infra_fault") is True:
            return Verdict("lost", True, result)
        return Verdict("green" if result.get("exit") == 0 else "red", True, result)
    return Verdict("lost" if _lease_expired(batch, reply, now) else "wait", True)


def _lease_expired(batch: Batch, reply: Dict[str, Any], now: datetime) -> bool:
    lock = reply.get("lock")
    if not isinstance(lock, dict) or lock.get("batch_id") != batch.id:
        return False
    until = bt.parse_iso(lock.get("lease_until"))
    return until is not None and now > until + LEASE_GRACE


class Reconciler:
    def __init__(self, store: Store, pro: ProPort, clock: Callable[[], datetime],
                 heartbeat_s: int, record_time: Callable[[int], None]) -> None:
        self.store, self.pro, self.clock = store, pro, clock
        self.heartbeat_s, self.record_time = heartbeat_s, record_time

    def _poll(self, batch: Batch) -> Optional[Dict[str, Any]]:
        try:
            return self.pro.status(batch.id, batch.nonce)
        except ProUnreachable:
            return None

    def run(self, repo: str) -> Outcome:
        """Poll outside any transaction, then apply the verdict in one short one."""
        snap = self.store.load(repo)
        batch = bt.active_batch(snap)
        if batch is None:
            return Outcome("idle")
        now = self.clock()
        if batch.state == "building":
            started = bt.parse_iso(batch.started_at)
            stuck = started is not None and (now - started).total_seconds() > self.heartbeat_s
            verdict = Verdict("lost" if stuck else "wait")
        else:
            verdict = judge(batch, self._poll(batch), snap.stats.pro_reachable_at, now,
                            self.heartbeat_s)
        return self._apply(repo, batch.id, verdict, now)

    def _apply(self, repo: str, batch_id: str, verdict: Verdict, now: datetime) -> Outcome:
        duration: List[int] = []
        with self.store.transaction(repo) as queue:
            batch = bt.find_batch(queue, batch_id)
            if batch is None or batch.state not in bt.ACTIVE:
                return Outcome("idle")
            if verdict.fresh:
                queue.stats.pro_reachable_at = iso_utc(now)
            result = verdict.result or {}
            if verdict.kind == "green":
                bt.apply_green(queue, batch, now)
            elif verdict.kind == "red":
                tests = result.get("failed_tests")
                bt.apply_red(queue, batch, tests if isinstance(tests, list) else [], now)
            elif verdict.kind == "lost":
                bt.apply_lost(queue, batch, now)
            if verdict.kind in ("green", "red") and isinstance(result.get("duration_s"), int):
                duration.append(result["duration_s"])
        if duration:
            self.record_time(duration[0])
        if verdict.kind == "lost":
            try:
                self.pro.cancel(batch_id)  # best effort: the runner may be gone
            except ProUnreachable:
                pass
        return Outcome("running" if verdict.kind == "wait" else verdict.kind, batch_id)
