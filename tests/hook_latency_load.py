"""Load-aware widening of the hook latency ceiling (pure helper plus a thin reader)."""

from __future__ import annotations

import os
from typing import Optional, Tuple

LOAD_FACTOR_CAP = 4.0


def load_scaled_ceiling(base: float, load: float, cores: int) -> Tuple[float, str]:
    """Return (ceiling, note). Quiet machine (load <= cores): base, empty note.

    Above that the ceiling grows by load/cores, capped at LOAD_FACTOR_CAP so a real
    regression of more than the cap still fails under any load.
    """
    if cores < 1 or load <= cores:
        return base, ""
    factor = min(load / cores, LOAD_FACTOR_CAP)
    note = (
        f"load-widened ceiling: base {base:.1f} ms x {factor:.2f} "
        f"(load {load:.1f} on {cores} cores, cap {LOAD_FACTOR_CAP:.1f})"
    )
    return base * factor, note


def current_ceiling(base: float, load: Optional[float] = None) -> Tuple[float, str]:
    """Apply load_scaled_ceiling with this machine's 1-min load and CPU count."""
    if load is None:
        load = os.getloadavg()[0]
    return load_scaled_ceiling(base, load, os.cpu_count() or 1)
