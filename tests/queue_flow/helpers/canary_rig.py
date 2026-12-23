"""Turn the outage breaker on for a dispatcher rig, and read or resolve its record."""
from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any, List, Optional, Sequence

from claudekit.queue import outage
from claudekit.queue.dispatch import Dispatcher
from tests.queue_flow.helpers.dispatch_fakes import Rig
from tests.queue_flow.helpers.outage_rig import ready

CANARY = ("tests/test_canary.py::test_ok",)


class FakeOracle:
    """Records each ``allow_start`` the dispatcher passes; never holds the runner."""

    def __init__(self) -> None:
        self.allowed: List[bool] = []

    def holds_runner(self, repo: str) -> bool:
        return False

    def step(self, repo: str, repo_cfg: Any, report: Any, allow_start: bool = True) -> None:
        self.allowed.append(allow_start)


def enable(disp: Dispatcher, repo: str = "demo", tests: Sequence[str] = CANARY) -> None:
    """Set ``canary_tests`` on the dispatcher's own config (empty = breaker off again)."""
    repos = dict(disp.d.cfg.repos)
    repos[repo] = dataclasses.replace(repos[repo], canary_tests=tuple(tests))
    disp.d.cfg = dataclasses.replace(disp.d.cfg, repos=repos)


def canary_rig(tmp_path: Path, entries: Optional[Sequence[Any]] = None,
               tests: Sequence[str] = CANARY, **cfg: Any) -> Rig:
    rig = Rig(tmp_path, [ready()] if entries is None else entries, **cfg)
    enable(rig.disp, tests=tests)
    rig.cfg = rig.disp.d.cfg
    return rig


def record(rig: Any) -> Any:
    """The stored outage record, or None when healthy."""
    return outage.load(rig.queue())


def trip(store: Any, clock: Any, repo: str = "demo") -> None:
    """Open an outage with no suspects."""
    with store.transaction(repo) as queue:
        outage.trip(queue, clock(), "test fault", [], "batch")


def pass_canary(rig: Any) -> List[int]:
    """A healthy canary verdict, applied directly (no canary run)."""
    with rig.store.transaction("demo") as queue:
        return outage.canary_passed(queue, rig.clock())


def starts(rig: Any) -> int:
    return sum(verb == "start" for verb, _ in rig.pro.calls)


def suspect(rig: Any, repo: str = "demo") -> None:
    """Open an outage whose suspects are every seeded entry."""
    with rig.store.transaction(repo) as queue:
        who = [{"pr": e.pr, "head_sha": e.head_sha} for e in queue.entries]
        outage.trip(queue, rig.clock(), "test fault", who, "batch")


def answer_canary(rig: Any, state: str = "done", result: Any = None, **over: Any) -> None:
    """``status`` answers the live canary (its id, nonce, sha) with a ``failing`` section."""

    def build(batch_id: str, _nonce: Any) -> Any:
        run = (record(rig) or {}).get("run")
        reply = {"ok": True, "kind": "ok", "verb": "status", "lock": None}
        if run and run["id"] == batch_id:
            body = {"state": state, "nonce": run["nonce"], "sha": run["sha"], "result": result}
            reply["failing"] = dict(body, **over)
        return reply

    rig.pro.replies["status"] = build


def asks(rig: Any) -> List[Any]:
    """The arguments of every ``failing`` call."""
    return [args for verb, args in rig.pro.calls if verb == "failing"]
