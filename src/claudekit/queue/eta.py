"""Queue ETAs and waiting order. Pure: no clock, no I/O."""
from __future__ import annotations

from typing import List, Optional, Sequence

from claudekit.queue.schema_types import Entry


def _round_s(suite_s: float, setup_s: float) -> float:
    return suite_s + setup_s


def member_eta_s(suite_s: Optional[float], setup_s: float, elapsed_s: float) -> Optional[int]:
    """Seconds left for a member of the active batch; never negative."""
    if suite_s is None:
        return None
    return int(max(0.0, _round_s(suite_s, setup_s) - elapsed_s))


def eta_s(index: int, cap: int, suite_s: Optional[float], setup_s: float,
          elapsed_s: Optional[float]) -> Optional[int]:
    """ETA of the ``index``-th (1-based) waiting entry.

    ``(S+U-E) + ceil(index/B)*(S+U)``; ``elapsed_s=None`` means no active batch.
    """
    if suite_s is None or index < 1 or cap < 1:
        return None
    one = _round_s(suite_s, setup_s)
    rest = 0.0 if elapsed_s is None else max(0.0, one - elapsed_s)
    rounds = -(-index // cap)
    return int(rest + rounds * one)


def _is_hotfix(entry: Entry) -> bool:
    return "hotfix" in entry.labels


def order_waiting(entries: Sequence[Entry]) -> List[Entry]:
    """Hotfix first, then oldest ``ready_at``, then PR number."""
    return sorted(entries, key=lambda e: (not _is_hotfix(e), e.ready_at or "", e.pr))
