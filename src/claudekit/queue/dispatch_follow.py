"""Post-reconcile follow-up of a tick: one bisect step, then the branch/worktree reaper."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable, List, Optional, Protocol

from claudekit.queue import alerts, land_rules, outage, outage_canary
from claudekit.queue import batch as bt
from claudekit.queue.bisect import Bisector, StepResult
from claudekit.queue.bisect_state import StateStore
from claudekit.queue.dispatch_reconcile import Waits
from claudekit.queue.reaper import ReaperGit, Target, default_targets, reap
from claudekit.queue.schema_types import Batch

if TYPE_CHECKING:  # dispatch imports this module; avoid the import cycle at runtime
    from claudekit.queue.dispatch import Deps, TickReport
    from claudekit.queue.dispatch_config import RepoCfg


class LandPort(Protocol):
    def step(self, repo: str, repo_cfg: Any, report: Any) -> None: ...


def keeps_would_land(d: "Deps", repo: str, repo_cfg: "RepoCfg") -> bool:
    """True when this dispatcher will land this repo: its would_land batches are still needed."""
    return d.lander is not None and land_rules.allowed(repo, repo_cfg.slug)


def _step_notes(d: "Deps", repo: str, res: StepResult) -> List[str]:
    if res.kind == "flaky":
        return [f"bisect_flaky:{res.batch_id}"]
    if res.kind == "aborted":
        return ["bisect_aborted"]
    if res.kind != "culprit":
        return []
    queue = d.store.load(repo)
    batch = bt.find_batch(queue, res.batch_id or "")
    culprits = [e.pr for e in (bt.members_of(queue, batch) if batch else [])
                if e.failure_reason == "bisect_culprit"]
    return [f"bisect_culprit:{pr}" for pr in culprits] or ["bisect_culprit"]


def _targets(bisector: Bisector, git: ReaperGit) -> Callable[[Batch], List[Target]]:
    """Batch branch plus every probe branch; a probe with no recorded sha takes its local tip."""
    local = git.local_branches()

    def of(batch: Batch) -> List[Target]:
        out = list(default_targets(batch))
        for branch, sha in bisector.probe_branches(batch):
            out.append(Target(branch, sha if sha is not None else local.get(branch)))
        return out

    return of


def _oracle_step(d: "Deps", repo: str, repo_cfg: "RepoCfg", report: "TickReport",
                 allow_start: bool) -> None:
    if d.oracle is None:
        return
    try:
        d.oracle.step(repo, repo_cfg, report, allow_start)
    except Exception as exc:
        report.notes.append(f"oracle_failed:{type(exc).__name__}")


def _land_step(d: "Deps", repo: str, repo_cfg: "RepoCfg", report: "TickReport") -> None:
    if d.lander is None:
        return
    try:
        d.lander.step(repo, repo_cfg, report)
    except Exception as exc:
        report.notes.append(f"land_failed:{type(exc).__name__}")


def alerts_step(d: "Deps", repo: str, repo_cfg: "RepoCfg", report: "TickReport") -> None:
    """Over-20-min and ready-for-merge items in one transaction; a failure is only a note."""
    landable = d.cfg.land == 1 and land_rules.allowed(repo, repo_cfg.slug)
    try:
        now = d.clock()
        with d.store.transaction(repo) as queue:
            alerts.apply(queue, now, d.cfg.heartbeat_s)
            alerts.ready_for_merge(queue, now, landable=landable)
    except Exception as exc:
        report.notes.append(f"alerts_failed:{type(exc).__name__}")


def _canary_step(d: "Deps", repo: str, repo_cfg: "RepoCfg", report: "TickReport") -> None:
    try:
        outage_canary.step(d, repo, repo_cfg, report)
    except Exception as exc:
        report.notes.append(f"canary_failed:{type(exc).__name__}")


def _may_start_oracle(d: "Deps", repo: str, breaker: bool, report: "TickReport") -> bool:
    """No new oracle run while a dry run holds the runner or an outage is open.

    An unreadable queue starts nothing.
    """
    if d.dry_run is not None and d.dry_run.holds_runner(repo):
        return False
    if not breaker:
        return True
    try:
        return not outage.is_open(d.store.load(repo))
    except Exception as exc:
        report.notes.append(f"outage_check_failed:{type(exc).__name__}")
        return False


def follow_up(d: "Deps", repo: str, repo_cfg: Optional["RepoCfg"], report: "TickReport") -> None:
    """Never raises: a failure becomes a note on the report."""
    if repo_cfg is None:
        return
    cfg = d.cfg
    breaker = bool(repo_cfg.canary_tests)
    try:
        bisector = Bisector(d.store, d.pro, d.git_for(repo), StateStore(cfg.state_dir / "bisect"),
                            d.clock, Waits(cfg.heartbeat_s, cfg.unreachable_cap_s, breaker))
        report.notes.extend(_step_notes(d, repo, bisector.step(repo)))
    except Exception as exc:
        report.notes.append(f"bisect_failed:{type(exc).__name__}")
        _canary_step(d, repo, repo_cfg, report)  # this branch returns early
        _oracle_step(d, repo, repo_cfg, report, False)
        return
    _canary_step(d, repo, repo_cfg, report)
    _oracle_step(d, repo, repo_cfg, report, _may_start_oracle(d, repo, breaker, report))
    _land_step(d, repo, repo_cfg, report)
    if d.reaper_for is None:
        return
    try:
        git = d.reaper_for(repo)
        rep = reap(d.store.load(repo), git, repo_cfg.clone, d.clock(),
                   branches_of=_targets(bisector, git),
                   keep_would_land=keeps_would_land(d, repo, repo_cfg))
        if rep.removed:
            report.notes.append(f"reaped:{len(rep.removed)}")
    except Exception as exc:
        report.notes.append(f"reap_failed:{type(exc).__name__}")
