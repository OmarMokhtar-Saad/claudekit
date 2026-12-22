"""Time the Pro spent suspended: not suite time, and a non-green run across it is not trusted."""
from __future__ import annotations

from typing import Any, Callable, Dict

SUSPEND_GAP_S = 60


class SuspendWatch:
    def __init__(self, clock: Callable[[], float], sleep: Callable[[float], None],
                 on_wake: Callable[[int], None]) -> None:
        self._clock, self._sleep, self._on_wake = clock, sleep, on_wake
        self.slept_s = 0

    def clock(self) -> float:
        return self._clock() - self.slept_s

    def sleep(self, seconds: float) -> None:
        before = self._clock()
        self._sleep(seconds)
        gap = int(self._clock() - before - seconds)
        if gap > SUSPEND_GAP_S:
            self.slept_s += gap
            self._on_wake(gap)


def watch_for(deps: Any, job: Any) -> SuspendWatch:
    def on_wake(gap: int) -> None:
        deps.lock.renew(job.batch_id, job.nonce, deps.cfg.lease_s)
        deps.log.write("alert", "suite_suspended", job.batch_id, f"{gap}s")

    return SuspendWatch(lambda: deps.clock().timestamp(), deps.sleep, on_wake)


def settle(out: Any, slept_s: int, fault_exit: int) -> Any:
    out.slept_s = slept_s
    if slept_s and out.exit != 0 and not (out.lost or out.cancelled):
        out.exit, out.timed_out = fault_exit, False
        out.suspended = out.infra_fault = True
    return out


def fault_flags(out: Any) -> Dict[str, bool]:
    names = ("infra_fault", "suspended")
    return {name: True for name in names if getattr(out, name)}
