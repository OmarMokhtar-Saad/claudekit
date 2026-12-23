"""Reconcile the active batch with the Pro runner: green, red, lost or still running."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Mapping, Optional

from claudekit.queue import batch as bt
from claudekit.queue import outage, runner_args
from claudekit.queue.checks import iso_utc
from claudekit.queue.dispatch_ports import ProPort
from claudekit.queue.pro_client import ProUnreachable
from claudekit.queue.runner_retry import MAX_RETRY
from claudekit.queue.schema_types import Batch, Queue
from claudekit.queue.store import Store

LEASE_GRACE = timedelta(seconds=60)


@dataclass(frozen=True)
class Outcome:
    kind: str  # idle | running | green | red | lost
    batch_id: Optional[str] = None


@dataclass(frozen=True)
class Verdict:
    kind: str  # wait | started | green | red | lost
    fresh: bool = False  # a reply carrying our nonce arrived: the runner is reachable
    result: Optional[Dict[str, Any]] = None
    charge: bool = True  # lost only: False requeues without counting an attempt
    why: str = ""  # uncharged loss: the reason shown on the entry
    fault: str = ""  # lost only: a runner fault, which trips the breaker


@dataclass(frozen=True)
class Waits:
    """How the runner is judged: its clocks, and whether a fault trips the outage breaker."""
    heartbeat_s: int
    unreachable_cap_s: int
    breaker: bool = False

    @classmethod
    def of(cls, heartbeat_s: int) -> "Waits":  # callers without a cap: cap = heartbeat
        return cls(heartbeat_s, heartbeat_s)


def _silent(batch: Batch, reachable_at: Optional[str], now: datetime, heartbeat_s: int) -> bool:
    last = max(t for t in (bt.parse_iso(batch.started_at), bt.parse_iso(reachable_at)) if t)
    return (now - last).total_seconds() > heartbeat_s


def _judge_done(raw: Any) -> Verdict:
    result: Dict[str, Any] = raw if isinstance(raw, dict) else {}
    if result.get("suspended") is True:
        return Verdict("lost", True, result, charge=False, why="Pro slept during the run")
    if result.get("infra_fault") is True:
        return Verdict("lost", True, result, fault="runner infrastructure fault")
    return Verdict("green" if result.get("exit") == 0 else "red", True, result)


def judge(batch: Batch, reply: Optional[Dict[str, Any]], reachable_at: Optional[str],
          now: datetime, waits: Waits) -> Verdict:
    """Pure decision from one ``status`` reply (None = unreachable) and the clocks."""
    if reply is None:  # unreachable is not lost: only the long cap gives up, and nobody is charged
        gone = _silent(batch, reachable_at, now, waits.unreachable_cap_s)
        return Verdict("lost" if gone else "wait", charge=False)
    quiet = (Verdict("lost", fault="runner heartbeat lost")
             if _silent(batch, reachable_at, now, waits.heartbeat_s) else Verdict("wait"))
    if reply.get("kind") == "error":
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
        return Verdict("lost", True, fault="suite run lost")
    if state == "done":
        return _judge_done(suite.get("result"))
    if _lease_expired(batch, reply, reachable_at):
        return Verdict("lost", True, fault="runner lease expired")
    return Verdict("wait", True)


def judge_building(batch: Batch, reply: Optional[Dict[str, Any]], reachable_at: Optional[str],
                   now: datetime, waits: Waits) -> Verdict:
    """No start reply yet. Adopt a run that did start; a building batch is never charged."""
    if reply is None:
        return judge(batch, None, reachable_at, now, waits)
    suite = reply.get("suite")
    if (isinstance(suite, dict) and suite.get("nonce") == batch.nonce
            and suite.get("sha") == batch.staging_sha):
        return Verdict("started", True)
    stuck = _silent(batch, None, now, waits.heartbeat_s)
    return Verdict("lost" if stuck else "wait", charge=False)


def pro_answers(pro: ProPort, batch_id: str) -> bool:
    try:
        pro.status(batch_id, None)
    except ProUnreachable:
        return False
    return True


def _lease_expired(batch: Batch, reply: Dict[str, Any], seen_at: Optional[str]) -> bool:
    """Stale at two sightings: a Pro that just woke shows one stale lease, then renews it."""
    lock = reply.get("lock")
    if not isinstance(lock, dict) or lock.get("batch_id") != batch.id:
        return False
    until, seen = bt.parse_iso(lock.get("lease_until")), bt.parse_iso(seen_at)
    return until is not None and seen is not None and seen > until + LEASE_GRACE


def breaker_on(repos: Mapping[str, Any], repo: str) -> bool:
    """The outage breaker is on for a repo only when it has ``canary_tests``."""
    return bool(getattr(repos.get(repo), "canary_tests", ()))


def _trip(queue: Queue, batch: Batch, why: str, now: datetime, charge: bool = True) -> None:
    """Requeue free; the members stay suspects until a canary decides who pays."""
    bt.apply_busy(queue, batch, now, f"{why}, requeued pending a runner check")
    outage.trip(queue, now, why, batch.members if charge else [], "batch")


def apply_start_reply(queue: Queue, batch: Batch, kind: Any, breaker: bool,
                      now: datetime) -> bool:
    """Apply the reply to ``start``; True = the run started."""
    if kind == "ok":
        bt.apply_started(queue, batch, now)
        return True
    if kind == "error" and breaker:
        _trip(queue, batch, "runner refused the start", now)
    else:
        bt.apply_busy(queue, batch, now, "runner busy, retry next tick"
                      if kind == "busy" else "runner refused the start")
    return False


def _apply_lost(queue: Queue, batch: Batch, verdict: Verdict, now: datetime,
                breaker: bool) -> None:
    """A charged loss counts an attempt; an uncharged one (silence, no start) requeues free."""
    if breaker and verdict.fault:
        _trip(queue, batch, verdict.fault, now, verdict.charge)
        return
    if verdict.charge:
        bt.apply_lost(queue, batch, now)
        return
    why = verdict.why or (
        "start never reached the runner" if batch.state == "building" else "Pro unreachable")
    bt.apply_busy(queue, batch, now, f"{why}, requeued (no attempt charged)")


def _listed(result: Optional[Dict[str, Any]], key: str) -> List[str]:
    """The valid test ids listed under ``key`` in this result."""
    raw = (result or {}).get(key)
    return [t for t in raw if runner_args.is_test_id(t)] if isinstance(raw, list) else []


def _waived_ids(result: Optional[Dict[str, Any]]) -> List[str]:
    """The test ids the quarantine list waived in this result."""
    return _listed(result, "quarantined_failed")


def _flaky_ids(result: Optional[Dict[str, Any]]) -> List[str]:
    """The test ids that passed on retry; capped here, the Pro's count is not trusted."""
    return _listed(result, "flaky_tests")[:MAX_RETRY]


def _green_note(result: Optional[Dict[str, Any]]) -> str:
    """Green-note suffix naming the waived and the flaky tests, or ``""``."""
    parts = (("waived (quarantine list)", _waived_ids(result)),
             ("flaky (passed on retry)", _flaky_ids(result)))
    return "".join(f"; {label}: {', '.join(ids)}"[:200] for label, ids in parts if ids)


def _apply_verdict(queue: Queue, batch: Batch, verdict: Verdict, now: datetime,
                   breaker: bool = False) -> None:
    """Move the batch to the state the verdict names; ``wait`` changes nothing."""
    if verdict.kind == "green":
        batch.flaky = _flaky_ids(verdict.result)
        bt.apply_green(queue, batch, now, _green_note(verdict.result),
                       _waived_ids(verdict.result))
    elif verdict.kind == "red":
        tests = (verdict.result or {}).get("failed_tests")
        bt.apply_red(queue, batch, tests if isinstance(tests, list) else [], now)
    elif verdict.kind == "started" and batch.state == "building":
        bt.apply_started(queue, batch, now)
    elif verdict.kind == "lost":
        _apply_lost(queue, batch, verdict, now, breaker)


class Reconciler:
    def __init__(self, store: Store, pro: ProPort, clock: Callable[[], datetime],
                 waits: Waits, record_time: Callable[[int], None]) -> None:
        self.store, self.pro, self.clock = store, pro, clock
        self.waits, self.record_time = waits, record_time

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
        decide = judge_building if batch.state == "building" else judge
        verdict = decide(batch, self._poll(batch), snap.stats.pro_reachable_at, now, self.waits)
        return self._apply(repo, batch.id, verdict, now)

    def _apply(self, repo: str, batch_id: str, verdict: Verdict, now: datetime) -> Outcome:
        duration: List[int] = []
        rescued: List[str] = []
        with self.store.transaction(repo) as queue:
            batch = bt.find_batch(queue, batch_id)
            if batch is None or batch.state not in bt.ACTIVE:
                return Outcome("idle")
            if verdict.fresh:
                queue.stats.pro_reachable_at = iso_utc(now)
            _apply_verdict(queue, batch, verdict, now, self.waits.breaker)
            if verdict.kind == "green":
                rescued = batch.flaky
            result = verdict.result or {}
            if verdict.kind in ("green", "red") and isinstance(result.get("duration_s"), int):
                duration.append(result["duration_s"])
        if duration:
            self.record_time(duration[0])
        if rescued:
            print(f"ALERT {repo}: flaky rescue in batch {batch_id}: {', '.join(rescued)}",
                  flush=True)
        if verdict.kind == "lost":
            try:
                self.pro.cancel(batch_id)  # best effort: the runner may be gone
            except ProUnreachable:
                pass
        return Outcome("running" if verdict.kind in ("wait", "started") else verdict.kind, batch_id)
