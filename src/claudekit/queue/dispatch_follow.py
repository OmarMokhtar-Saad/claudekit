"""Post-reconcile follow-up of a tick: one bisect step, then the branch/worktree reaper."""
from __future__ import annotations

from typing import TYPE_CHECKING, Callable, List, Optional

from claudekit.queue import batch as bt
from claudekit.queue.bisect import Bisector, StepResult
from claudekit.queue.bisect_state import StateStore
from claudekit.queue.reaper import ReaperGit, Target, default_targets, reap
from claudekit.queue.schema_types import Batch

if TYPE_CHECKING:  # dispatch imports this module; avoid the import cycle at runtime
    from claudekit.queue.dispatch import Deps, TickReport
    from claudekit.queue.dispatch_config import RepoCfg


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


def follow_up(d: "Deps", repo: str, repo_cfg: Optional["RepoCfg"], report: "TickReport") -> None:
    """Never raises: a failure becomes a note on the report."""
    if repo_cfg is None:
        return
    cfg = d.cfg
    try:
        bisector = Bisector(d.store, d.pro, d.git_for(repo), StateStore(cfg.state_dir / "bisect"),
                            d.clock, cfg.heartbeat_s)
        report.notes.extend(_step_notes(d, repo, bisector.step(repo)))
    except Exception as exc:
        report.notes.append(f"bisect_failed:{type(exc).__name__}")
        _oracle_step(d, repo, repo_cfg, report, False)
        return
    _oracle_step(d, repo, repo_cfg, report, True)
    if d.reaper_for is None:
        return
    try:
        git = d.reaper_for(repo)
        rep = reap(d.store.load(repo), git, repo_cfg.clone, d.clock(),
                   branches_of=_targets(bisector, git))
        if rep.removed:
            report.notes.append(f"reaped:{len(rep.removed)}")
    except Exception as exc:
        report.notes.append(f"reap_failed:{type(exc).__name__}")
