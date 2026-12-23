"""The canary: rerun the repo's ``canary_tests`` on trunk while an outage is open.

Only :func:`step` writes ``Queue.outage["run"]``. Git and Pro calls stay outside transactions.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Callable, Dict, Optional

from claudekit.queue import batch as bt
from claudekit.queue import outage
from claudekit.queue.pro_client import ProUnreachable
from claudekit.queue.schema_types import Queue

if TYPE_CHECKING:  # dispatch_follow imports this module; avoid the cycle at runtime
    from claudekit.queue.dispatch import Deps, TickReport
    from claudekit.queue.dispatch_config import RepoCfg

Run = Dict[str, Any]


@dataclass(frozen=True)
class _Ctx:
    d: "Deps"
    repo: str
    repo_cfg: "RepoCfg"
    report: "TickReport"

    def age_s(self, stamp: Optional[str]) -> float:
        then = bt.parse_iso(stamp)
        return float("inf") if then is None else (self.d.clock() - then).total_seconds()


def _branch(run_id: str) -> str:
    return f"queue/batch-{run_id}"


def _write(c: _Ctx, run_id: str, change: Callable[[Queue, datetime], object]) -> bool:
    """Apply ``change`` in a transaction, only while ``run_id`` is still the live run."""
    with c.d.store.transaction(c.repo) as queue:
        run = (outage.load(queue) or {}).get("run")
        if run is None or run["id"] != run_id:
            return False
        change(queue, c.d.clock())
    return True


def _delete_branch(c: _Ctx, run: Run) -> None:
    """Best effort. A remote branch that moved is not ours to delete."""
    if c.d.reaper_for is None:
        return
    try:
        reaper, branch = c.d.reaper_for(c.repo), _branch(run["id"])
        if reaper.remote_tip(branch) == run["sha"]:
            reaper.delete_remote(branch)
        if branch in reaper.local_branches():
            reaper.delete_local(branch)
    except Exception as exc:
        c.report.notes.append(f"canary_branch_kept:{type(exc).__name__}")


def _drop(c: _Ctx, run: Run) -> None:
    if _write(c, run["id"], outage.drop_run):
        _delete_branch(c, run)


def _fault(c: _Ctx, run: Run, why: str) -> None:
    if _write(c, run["id"], lambda q, now: outage.canary_failed(q, now, why)):
        c.report.notes.append("canary_fault")
        _delete_branch(c, run)


def _passed(c: _Ctx, run: Run) -> None:
    if _write(c, run["id"], outage.canary_passed):
        c.report.notes.append("canary_passed")
        _delete_branch(c, run)


def _ensure_pushed(c: _Ctx, run: Run) -> None:
    """Idempotent: nothing to do when the remote already has the run's sha."""
    branch = _branch(run["id"])
    if c.d.reaper_for is not None:
        reaper = c.d.reaper_for(c.repo)
        if reaper.remote_tip(branch) == run["sha"]:
            return
        if branch in reaper.local_branches():
            reaper.delete_local(branch)
    git = c.d.git_for(c.repo)
    tree = git.open_tree(run["id"], run["sha"])
    try:
        git.push_batch(tree, run["id"])
    finally:
        git.close_tree(tree)


def _ask(c: _Ctx, run: Run) -> None:
    _ensure_pushed(c, run)
    try:
        reply = c.d.pro.failing(run["id"], run["sha"], run["nonce"],
                                list(c.repo_cfg.canary_tests))
    except ProUnreachable:
        reply = None
    kind = None if reply is None else reply.get("kind")
    if kind == "ok":
        _write(c, run["id"], outage.asked)
    elif kind == "error":
        _fault(c, run, "canary refused by the runner")
    elif c.age_s(run["created_at"]) > c.d.cfg.unreachable_cap_s:  # busy, mismatch: never a Fault
        _drop(c, run)


def _poll(c: _Ctx, run: Run) -> None:
    try:
        reply = c.d.pro.status(run["id"], None)
    except ProUnreachable:  # unreachable is not broken: only the long cap gives up
        if c.age_s(run["asked_at"]) > c.d.cfg.unreachable_cap_s:
            _drop(c, run)
        return
    got = reply.get("failing") if reply.get("kind") == "ok" else None
    if not (isinstance(got, dict) and got.get("nonce") == run["nonce"]
            and got.get("sha") == run["sha"]):
        if c.age_s(run["asked_at"]) > c.d.cfg.heartbeat_s:
            _fault(c, run, "no canary reply from the runner")
        return
    result = got.get("result")
    if isinstance(result, dict) and result.get("suspended") is True:
        _write(c, run["id"], lambda q, now: outage.reask(q))
    elif got.get("state") == "done" and outage.healthy(result):
        _passed(c, run)
    elif got.get("state") in ("done", "lost"):
        _fault(c, run, "canary run lost" if got.get("state") == "lost" else "canary failed")
    else:
        _write(c, run["id"], outage.asked)  # still running: a heartbeat


def _create(c: _Ctx, queue: Queue) -> None:
    now = c.d.clock()
    record = outage.load(queue)
    if record is None or not outage.due(queue, now, c.d.cfg.canary_interval_s):
        return
    sha = c.d.git_for(c.repo).fetch_trunk(queue.trunk)
    seed = f"{c.repo}|{record['since']}|{record['probes']}".encode()
    run_id = f"b-{now.astimezone(timezone.utc):%Y%m%d}-{hashlib.sha256(seed).hexdigest()[:6]}"
    nonce = bt.make_ids(now, c.d.uuid)[1]
    with c.d.store.transaction(c.repo) as live:
        current = outage.load(live)
        if current is None or current["run"] is not None:
            return
        run = outage.new_run(live, now, run_id, sha, nonce)
    if run is None:
        return
    _ask(c, run)


def _clear(c: _Ctx) -> None:
    """``canary_tests`` was removed: close the outage, charge nobody."""
    with c.d.store.transaction(c.repo) as queue:
        run = (outage.load(queue) or {}).get("run")
        queue.outage = None
    c.report.notes.append("outage_cleared")
    if run is not None:
        _delete_branch(c, run)


def _git_failed(c: _Ctx, exc: Exception) -> None:
    c.report.notes.append(f"canary_failed:{type(exc).__name__}")
    with c.d.store.transaction(c.repo) as queue:
        run = (outage.load(queue) or {}).get("run")
        outage.drop_run(queue, c.d.clock())
    if run is not None:
        _delete_branch(c, run)


def step(d: "Deps", repo: str, repo_cfg: "RepoCfg", report: "TickReport") -> None:
    """One tick of the canary: create a due run, ask for it, or judge the live one."""
    c = _Ctx(d, repo, repo_cfg, report)
    queue = d.store.load(repo)
    record = outage.load(queue)
    if record is None:
        return
    if not repo_cfg.canary_tests:
        _clear(c)
        return
    run = record["run"]
    try:
        if run is None:
            _create(c, queue)
        elif run["asked"]:
            _poll(c, run)
        else:
            _ask(c, run)
    except Exception as exc:
        _git_failed(c, exc)
