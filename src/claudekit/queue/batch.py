"""Batch selection and state transitions. Pure over the queue; events only via ``append_event``."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable, Collection, List, Optional, Sequence, Tuple

from claudekit.queue import runner_args
from claudekit.queue.checks import append_event, iso_utc
from claudekit.queue.eta import order_waiting
from claudekit.queue.schema_types import TERMINAL, Batch, Entry, Queue

LOST_CAP = 3
NEEDS_OWNER = "needs-owner"
ACTIVE = ("building", "testing")


def parse_iso(text: Optional[str]) -> Optional[datetime]:
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def active_batch(queue: Queue) -> Optional[Batch]:
    return next((b for b in queue.batches if b.state in ACTIVE), None)


def find_batch(queue: Queue, batch_id: str) -> Optional[Batch]:
    return next((b for b in queue.batches if b.id == batch_id), None)


def members_of(queue: Queue, batch: Batch) -> List[Entry]:
    prs = [m["pr"] for m in batch.members]
    by_pr = {e.pr: e for e in queue.entries}
    return [by_pr[p] for p in prs if p in by_pr]


def is_live(entry: Entry, batch: Batch) -> bool:
    """Still owned by this batch: same batch id and not in a terminal state."""
    return entry.batch_id == batch.id and entry.state not in TERMINAL


def live_members(queue: Queue, batch: Batch) -> List[Entry]:
    return [e for e in members_of(queue, batch) if is_live(e, batch)]


def has_gone_member(queue: Queue, batch: Batch) -> bool:
    return len(live_members(queue, batch)) != len(batch.members)


def has_moved_member(queue: Queue, batch: Batch) -> bool:
    """A live member whose head is no longer the one this batch was built from."""
    heads = {m["pr"]: m.get("head_sha") for m in batch.members}  # old batches may lack it
    return any(heads.get(e.pr) not in (None, e.head_sha) for e in live_members(queue, batch))


def _waiting(queue: Queue, excluded: Collection[int]) -> List[Entry]:
    return [e for e in queue.entries if e.state == "ready" and not e.recheck
            and e.batch_id is None and e.pr not in excluded]


def select(queue: Queue, excluded: Collection[int], cap: int) -> List[Entry]:
    """Waiting ready entries (hotfix first, then ready_at), at most ``cap``."""
    return order_waiting(_waiting(queue, excluded))[:max(0, cap)]


def should_linger(queue: Queue, excluded: Collection[int], cap: int, linger_s: int,
                  now: datetime) -> bool:
    """True while the oldest waiting entry is younger than ``linger_s`` and the batch is not
    full. Hotfix, a full batch, or any entry with an unparsable ``ready_at`` never linger."""
    waiting = _waiting(queue, excluded)
    if linger_s <= 0 or not waiting or len(waiting) >= cap:
        return False
    if any("hotfix" in e.labels for e in waiting):
        return False
    parsed = [parse_iso(e.ready_at) for e in waiting]
    stamps = [t for t in parsed if t is not None]
    if len(stamps) != len(parsed):
        return False
    return (now - min(stamps)).total_seconds() < linger_s


def make_ids(now: datetime, uuid: Callable[[], str]) -> Tuple[str, str]:
    """(batch id ``b-yyyymmdd-<6hex>``, 32-hex nonce); both validated like the runner does."""
    batch_id = f"b-{now.astimezone(timezone.utc):%Y%m%d}-{uuid()[:6]}"
    nonce = ""
    while len(nonce) < 32:
        nonce += uuid()
    nonce = nonce[:32]
    if not (runner_args.is_batch_id(batch_id) and runner_args.is_nonce(nonce)):
        raise ValueError("uuid factory must give hex")
    return batch_id, nonce


def new_batch(queue: Queue, members: Sequence[Entry], base_sha: str, staging_sha: str,
              batch_id: str, nonce: str, worktree: str, now: datetime) -> Batch:
    batch = Batch(id=batch_id, base_sha=base_sha, staging_sha=staging_sha,
                  members=[{"pr": e.pr, "head_sha": e.head_sha} for e in members],
                  state="building", nonce=nonce, started_at=iso_utc(now), worktree=worktree)
    queue.batches.append(batch)
    for entry in members:
        entry.batch_id = batch_id
    return batch


def _flag(entry: Entry) -> None:
    if NEEDS_OWNER not in entry.labels:
        entry.labels.append(NEEDS_OWNER)


def _free(entry: Entry) -> None:
    entry.batch_id = None
    entry.position = entry.eta_s = None


def apply_started(queue: Queue, batch: Batch, now: datetime) -> None:
    batch.state = "testing"
    for entry in live_members(queue, batch):
        append_event(queue, entry, "testing", f"suite started in {batch.id}", now)


def apply_conflicts(queue: Queue, prs: Sequence[int], now: datetime) -> None:
    for entry in (e for e in queue.entries if e.pr in prs):
        entry.failure_reason = "conflict"
        _flag(entry)
        _free(entry)
        append_event(queue, entry, "failed", "rebase needed", now)


def apply_green(queue: Queue, batch: Batch, now: datetime, extra: str = "",
                waived: Sequence[str] = ()) -> None:
    batch.state, batch.finished_at = "would_land", iso_utc(now)
    batch.waived = list(waived)
    for entry in live_members(queue, batch):
        append_event(queue, entry, "ready", f"would land{extra}", now)


def apply_red(queue: Queue, batch: Batch, failed_tests: Sequence[str], now: datetime) -> None:
    if has_gone_member(queue, batch):  # the red code will not land, so it proves nothing
        apply_stale(queue, batch, now, "batch red with a gone member; rebuilt without it")
        return
    if has_moved_member(queue, batch):
        apply_stale(queue, batch, now, "batch red on an old head; re-queued at the new head")
        return
    members = members_of(queue, batch)
    clean = [t for t in failed_tests if runner_args.is_test_id(t)]
    if len(members) > 1:
        batch.state = "bisecting"
    else:
        batch.state, batch.finished_at = "red", iso_utc(now)
    checks_only = bool(failed_tests) and all(map(runner_args.is_check_id, failed_tests))
    note = "checks red, suite skipped" if checks_only else "suite red"
    for entry in members:
        if len(members) == 1:
            entry.failure_reason, entry.failed_tests = "suite_red", clean
            _free(entry)
            append_event(queue, entry, "failed", note, now)
        else:
            entry.failure_reason, entry.failed_tests = "red_batch", clean
            append_event(queue, entry, "bisecting", "batch red; searching for the culprit", now)


def _cancel(queue: Queue, batch: Batch, now: datetime) -> List[Entry]:
    batch.state, batch.finished_at = "cancelled", iso_utc(now)
    members = live_members(queue, batch)
    for entry in members:
        _free(entry)
    return members


def charge_lost(queue: Queue, entry: Entry, now: datetime,
                note: str = "runner heartbeat lost, requeued") -> None:
    """Count one lost attempt: ``failed`` at LOST_CAP, else ``ready``. No eligibility guard."""
    entry.attempts += 1
    _flag(entry)
    if entry.attempts >= LOST_CAP:
        entry.failure_reason = "runner_lost"
        append_event(queue, entry, "failed", "runner lost 3 times; owner action needed", now)
    else:
        append_event(queue, entry, "ready", note, now)


def apply_lost(queue: Queue, batch: Batch, now: datetime) -> None:
    for entry in _cancel(queue, batch, now):
        charge_lost(queue, entry, now)


def apply_stale(queue: Queue, batch: Batch, now: datetime, note: str) -> None:
    """Trunk moved under a green batch: cancel it and requeue every member for a rebuild."""
    for entry in _cancel(queue, batch, now):
        append_event(queue, entry, "ready", note, now)


def apply_landed(queue: Queue, batch: Batch, sha: str, now: datetime) -> None:
    """The staging sha is on main. The only writer allowed to touch a non-live entry: a member
    removed or cancelled with the same head is on main all the same (crash recovery). Merged ones
    get no second event; a re-enqueued new head is not on main."""
    batch.state = "landed"
    heads = {m["pr"]: m["head_sha"] for m in batch.members}
    for entry in members_of(queue, batch):
        if entry.state == "merged" or entry.head_sha != heads[entry.pr]:
            continue
        append_event(queue, entry, "merged", f"landed {sha[:7]} on main", now)
        entry.merged_at = iso_utc(now)
        entry.batch_id = None


def apply_busy(queue: Queue, batch: Batch, now: datetime,
               note: str = "runner busy, retry next tick") -> None:
    for entry in _cancel(queue, batch, now):
        append_event(queue, entry, "ready", note, now)
