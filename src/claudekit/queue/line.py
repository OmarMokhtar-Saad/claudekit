"""One-line queue summary for the statusline. Pure: reads through ``Store.load``, never writes."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable, List, Optional, Tuple

from claudekit.queue.checks import clean_text
from claudekit.queue.schema_types import TERMINAL, Entry, Queue
from claudekit.queue.store import Store, StoreError

NEEDS_LABEL = "needs-owner"
STALE_S = 180
WIDTH = 120
SEP = " · "
BATCH_ID_CAP = 10
COUNT_CAP = 99
COPY_MIN_CAP = 999
STATE_RANK = (("testing", 0), ("bisecting", 0), ("ready", 1))
NOT_NEEDING = ("merged", "cancelled", "removed")
TIME_FMT = "%Y-%m-%dT%H:%M:%SZ"
NO_POSITION = 10**9


@dataclass(frozen=True)
class LineResult:
    text: str
    errors: Tuple[str, ...]


def parse_iso_utc(value: object) -> Optional[datetime]:
    """Parse ``%Y-%m-%dT%H:%M:%SZ``; anything else returns None. Never raises."""
    if not isinstance(value, str):
        return None
    try:
        return datetime.strptime(value, TIME_FMT).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _load(store: Store, repo: Optional[str]) -> Tuple[List[Queue], List[str]]:
    names = [repo] if repo else store.repos()
    queues: List[Queue] = []
    errors: List[str] = []
    for name in names:
        try:
            queues.append(store.load(name))
        except StoreError as exc:
            errors.append(str(exc))
    return queues, errors


def _lead(queues: List[Queue]) -> Optional[Tuple[str, Entry]]:
    ranks = dict(STATE_RANK)
    best = None
    best_key: Optional[tuple] = None
    for queue in queues:
        for entry in queue.entries:
            rank = ranks.get(entry.state)
            if entry.state in TERMINAL or rank is None:
                continue
            pos = entry.position if entry.position is not None else NO_POSITION
            key = (rank, pos, entry.enqueued_at, queue.repo, entry.pr)
            if best_key is None or key < best_key:
                best, best_key = (queue.repo, entry), key
    return best


def _eta_text(eta_s: int) -> str:
    if eta_s < 60:
        return "<1m"
    n = -(-eta_s // 60)
    return f"{n}m" if n < 120 else f"{n // 60}h{n % 60:02d}m"


def _lead_text(repo: str, entry: Entry) -> str:
    text = f"{repo} #{entry.pr} {entry.state}"
    cleaned = clean_text(entry.batch_id or "", 200)
    if cleaned:
        bid = cleaned if len(cleaned) <= BATCH_ID_CAP else cleaned[: BATCH_ID_CAP - 1] + "…"
        text += f" {bid}"
    if entry.eta_s is not None:
        text += f"·ETA {_eta_text(entry.eta_s)}"
    return text


def _count(n: int) -> str:
    return str(n) if n <= COUNT_CAP else f"{COUNT_CAP}+"


def _copy_age(age_s: int) -> str:
    m = age_s // 60
    return f"{m}m" if m <= COPY_MIN_CAP else f"{COPY_MIN_CAP}m+"


def _min_age_s(stamps: Iterable[object], now: datetime) -> Optional[int]:
    ages = []
    for stamp in stamps:
        moment = parse_iso_utc(stamp)
        if moment is not None:
            ages.append(int((now - moment).total_seconds()))
    return min(ages) if ages else None


def _fit(lead: str, tail: str) -> str:
    if not tail:
        return lead if len(lead) <= WIDTH else lead[: WIDTH - 1] + "…"
    if not lead:
        return tail
    budget = WIDTH - len(SEP) - len(tail)
    if budget <= 1:
        return tail
    if len(lead) <= budget:
        return lead + SEP + tail
    return lead[: budget - 1] + "…" + SEP + tail


def _segments(queues: List[Queue], failed: bool, is_mirror: bool, now: datetime) -> List[str]:
    entries = [e for q in queues for e in q.entries]
    open_entries = [e for e in entries if e.state not in TERMINAL]
    needs = sum(1 for e in entries if NEEDS_LABEL in e.labels and e.state not in NOT_NEEDING)
    over = sum(1 for e in open_entries if e.over_20min)
    parts: List[str] = []
    if needs:
        parts.append(f"{_count(needs)} needs you")
    if over:
        parts.append(f"{_count(over)} over 20m")
    if failed:
        parts.append("queue unreadable")
    if not open_entries:
        return parts
    pro_age = _min_age_s((q.stats.pro_reachable_at for q in queues), now)
    if pro_age is not None and pro_age > STALE_S:
        parts.append("Pro unreachable")
    copy_age = _min_age_s((q.stats.mirror_at for q in queues), now) if is_mirror else None
    if copy_age is not None and copy_age > STALE_S:
        parts.append(f"(Air copy {_copy_age(copy_age)} old)")
    return parts


def build(store: Store, repo: Optional[str], is_mirror: bool, now: datetime) -> LineResult:
    queues, errors = _load(store, repo)
    lead = _lead(queues)
    tail = SEP.join(_segments(queues, bool(errors), is_mirror, now))
    return LineResult(_fit(_lead_text(*lead) if lead else "", tail), tuple(errors))
