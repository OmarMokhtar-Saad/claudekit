"""Preflight for the oracle: is the Pro runner's suite timeout long enough for a full re-run?"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from statistics import median
from typing import Optional

from claudekit.queue import batch as bt
from claudekit.queue import runner_config
from claudekit.queue.schema_types import Queue

FLOOR_S = 2800  # ~1.5x the slowest loaded parallel run (1862 s, 2026-12-21); the median rule raises it
_RECENT = 10
_MIN_BATCHES = 3
_REACHED = ("would_land", "green", "landed")


@dataclass(frozen=True)
class PreflightResult:
    ok: bool
    required_s: int
    configured_s: Optional[int]
    reason: str


def _durations(queue: Queue) -> list:
    out = []
    for b in queue.batches:
        if b.state not in _REACHED:
            continue
        start, end = bt.parse_iso(b.started_at), bt.parse_iso(b.finished_at)
        if start and end and end >= start:
            out.append((end, (end - start).total_seconds()))
    return [secs for _, secs in sorted(out, key=lambda pair: pair[0])[-_RECENT:]]


def required_s(queue: Queue, floor_s: int = FLOOR_S) -> int:
    secs = _durations(queue)
    if len(secs) < _MIN_BATCHES:
        return floor_s
    return int(max(floor_s, 1.5 * median(secs)))


def check_timeout(runner_cfg_path: Path, queue: Queue,
                  suite_s_floor: int = FLOOR_S) -> PreflightResult:
    """Never raises; a missing runner config is skipped (this host is not the Pro)."""
    need = required_s(queue, suite_s_floor)
    path = Path(runner_cfg_path).expanduser()
    if not path.exists():
        return PreflightResult(True, need, None, "skipped: no runner config on this host")
    try:
        configured = runner_config.load(path).suite_timeout_s
    except runner_config.ConfigError as exc:
        return PreflightResult(False, need, None, f"runner config not usable: {exc}")
    if configured >= need:
        return PreflightResult(True, need, configured,
                               f"suite_timeout_s {configured} >= required {need}")
    return PreflightResult(False, need, configured,
                           f"suite_timeout_s {configured} is below required {need} "
                           "(raise Pro suite_timeout_s)")
