"""Adaptive batch window: a red dispatcher batch halves the next one, any other grows it by one."""
from __future__ import annotations

from typing import Callable, Sequence, Tuple

from claudekit.queue.dispatch_config import SLOW_SUITE_S, DispatchConfig, effective_cap
from claudekit.queue.dispatch_stats import KEEP
from claudekit.queue.schema_types import Batch, Queue
from claudekit.queue.store import Store

FINISHED = ("red", "would_land", "landed", "green")


def window(cap: int, batches: Sequence[Batch]) -> int:
    """Fold the last ``KEEP`` finished dispatcher batches, oldest first, starting from ``cap``."""
    done = sorted((b for b in batches if b.created_by == "dispatcher"
                   and b.state in FINISHED and b.finished_at),
                  key=lambda b: b.finished_at or "")
    width = cap
    for b in done[-KEEP:]:
        width = max(1, width // 2) if b.state == "red" else min(cap, width + 1)
    return width


def repo_cap(cfg: DispatchConfig, queue: Queue) -> Tuple[int, str]:
    """The next batch's size and why: ``slow_suite``, ``window`` or ``config``."""
    median = queue.stats.median_suite_s or cfg.seed_suite_s
    base = effective_cap(cfg.batch_cap, median)
    if median is not None and median > SLOW_SUITE_S:
        return 1, "slow_suite"
    width = window(cfg.batch_cap, queue.batches)
    if cfg.adaptive_window == 1 and width < base:
        return width, "window"
    return base, "config"


def cap_fn(cfg: DispatchConfig, store: Store) -> Callable[[str], int]:
    """The per-repo cap as a function of the repo name, read fresh on each call."""
    return lambda repo: repo_cap(cfg, store.load(repo))[0]
