"""Positions, ETAs and queue stats, plus the ``.suite-times.json`` sidecar of suite durations."""
from __future__ import annotations

import json
import os
import statistics
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

from claudekit.queue import eta
from claudekit.queue.batch import ACTIVE, find_batch, parse_iso
from claudekit.queue.checks import iso_utc
from claudekit.queue.schema_types import TERMINAL, Entry, Queue

SIDECAR = ".suite-times.json"
KEEP = 20
OVER = timedelta(minutes=20)
_DONE = ("would_land", "red", "landed")


def load_times(root: Path) -> List[int]:
    """Last durations; a missing, corrupt or odd sidecar is an empty history."""
    try:
        data = json.loads((Path(root) / SIDECAR).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    return [d for d in data if isinstance(d, int) and not isinstance(d, bool) and d >= 0][-KEEP:]


def record_time(root: Path, duration_s: int) -> None:
    """Append one suite duration (atomic replace); never raises on a bad existing file."""
    root = Path(root)
    times = (load_times(root) + [int(duration_s)])[-KEEP:]
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / f"{SIDECAR}.tmp-{os.getpid()}"
    tmp.write_text(json.dumps(times), encoding="utf-8")
    os.replace(tmp, root / SIDECAR)


def median_suite(times: List[int], seed: Optional[int]) -> Optional[int]:
    return int(statistics.median(times)) if times else seed


def _is_would_land(queue: Queue, entry: Entry) -> bool:
    batch = find_batch(queue, entry.batch_id) if entry.batch_id else None
    return batch is not None and batch.state == "would_land"


def _clear(entry: Entry) -> None:
    entry.position = entry.eta_s = None


def _rank(queue: Queue, suite_s: Optional[int], setup_s: int, cap: int, now: datetime) -> None:
    active = next((b for b in queue.batches if b.state in ACTIVE), None)
    started = parse_iso(active.started_at) if active else None
    elapsed = max(0.0, (now - started).total_seconds()) if started else None
    place = 0
    in_batch: Dict[int, Entry] = {e.pr: e for e in queue.entries if active and e.batch_id == active.id}
    for member in active.members if active else []:
        entry = in_batch.get(member["pr"])
        if entry is not None:
            place += 1
            entry.position = place
            entry.eta_s = eta.member_eta_s(suite_s, setup_s, elapsed or 0.0)
    waiting = [e for e in queue.entries if e.state == "ready" and e.batch_id is None]
    for index, entry in enumerate(eta.order_waiting(waiting), start=1):
        entry.position = place + index
        entry.eta_s = eta.eta_s(index, cap, suite_s, setup_s, elapsed)
    ranked = {e.pr for e in in_batch.values()} | {e.pr for e in waiting}
    for entry in queue.entries:
        if entry.pr not in ranked:
            _clear(entry)


def _flag_slow(queue: Queue, now: datetime, count_would_land: bool = False) -> None:
    for entry in queue.entries:
        ready = parse_iso(entry.ready_at)
        slow = (ready is not None and entry.state not in TERMINAL and entry.state != "queued"
                and (count_would_land or not _is_would_land(queue, entry)) and now - ready > OVER)
        if slow and not entry.over_20min:
            queue.stats.over_20min_total += 1
        entry.over_20min = slow


def refresh(queue: Queue, now: datetime, times: List[int], setup_s: int,
            seed_suite_s: Optional[int], cap: int, *, count_would_land: bool = False) -> None:
    """Recompute positions, ETAs, over-20-min flags and the stats block (no events)."""
    stats = queue.stats
    stats.median_suite_s = median_suite(times, seed_suite_s)
    stats.setup_s = setup_s
    _rank(queue, stats.median_suite_s, setup_s, cap, now)
    _flag_slow(queue, now, count_would_land)
    finished = [b for b in queue.batches if b.state in _DONE][-KEEP:]
    stats.red_rate_last20 = (sum(b.state == "red" for b in finished) / len(finished)
                             if finished else 0.0)
    stats.batches_total = len(queue.batches)
    stats.last_tick_at = stats.mirror_at = iso_utc(now)
