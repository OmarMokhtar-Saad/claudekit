"""The oracle facade: one ``step`` per dispatcher tick, and ``holds_runner`` for ``_build``."""
from __future__ import annotations

from typing import Any, List

from claudekit.queue import oracle_ci, oracle_clean, oracle_enrol, oracle_hold, oracle_start
from claudekit.queue.oracle_deps import OracleDeps
from claudekit.queue.oracle_enrol import Ctx
from claudekit.queue.oracle_store import OracleStoreError, prune


class Oracle:
    def __init__(self, deps: OracleDeps) -> None:
        self.deps = deps

    def holds_runner(self, repo: str) -> bool:
        """True while an oracle run is ``running``/``yielding``; False if disabled or unreadable."""
        if not self.deps.enabled:
            return False
        try:
            journal = self.deps.journal.load(repo)
        except OracleStoreError:
            return False
        return journal is not None and oracle_hold.holding(journal) is not None

    def step(self, repo: str, repo_cfg: Any, report: Any, allow_start: bool = True) -> None:
        """Never raises: a failure becomes the report note ``oracle_failed:<Exc>``."""
        if not self.deps.enabled:
            return
        notes = report.notes if report is not None else []
        try:
            self._step(repo, repo_cfg, notes, allow_start)
        except Exception as exc:
            notes.append(f"oracle_failed:{type(exc).__name__}")

    def _step(self, repo: str, repo_cfg: Any, notes: List[str], allow_start: bool) -> None:
        deps = self.deps
        now = deps.clock()
        journal = deps.journal.ensure(repo, now)
        ctx = Ctx(now, notes, allow_start, getattr(repo_cfg, "slug", repo))
        oracle_enrol.enrol(deps, repo, journal, ctx)
        entry = oracle_hold.holding(journal)
        if entry is not None:
            oracle_hold.poll(deps, repo, journal, entry, ctx)
        oracle_start.start_one(deps, repo, journal, ctx)
        oracle_ci.ci_stage(deps, repo, journal, ctx)
        oracle_clean.clean(deps, repo, journal)
        if prune(journal, now):
            deps.journal.save(journal)
