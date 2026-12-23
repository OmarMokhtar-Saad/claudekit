"""The oracle's injected dependencies in one frozen bundle."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Optional


@dataclass(frozen=True)
class OracleDeps:
    store: Any
    journal: Any
    pro: Any
    git_for: Callable[[str], Any]
    reaper_for: Callable[[str], Any]
    ci: Any
    clock: Callable[[], Any]
    heartbeat_s: int
    cap_for: Callable[[str], Any]
    enabled: bool = True
    unreachable_cap_s: Optional[int] = None  # None = heartbeat_s
    actions_down: Optional[Callable[[], bool]] = None  # None = no CI hold
