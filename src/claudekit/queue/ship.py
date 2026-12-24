"""`ck ship`: check everything, then push, open the PR and enqueue it. No side effect before the checks."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, List, Mapping, Optional, Tuple

from claudekit.queue import receipt, workid
from claudekit.queue.config import Config
from claudekit.queue.docs_glob import DocsDiff
from claudekit.queue.sessions import SESSION_ID_RE, SessionStore, default_root
from claudekit.queue.ship_vcs import PrInfo, Vcs, VcsError
from claudekit.queue.transport import (
    Run,
    Transport,
    TransportError,
    make_transport,
    validate_enqueue,
)

_GENERATED_ID = re.compile(r"(?<![A-Za-z0-9._])w-\d{8}-[0-9a-f]{6}(?![A-Za-z0-9._])")


class ShipRefused(Exception):
    """A check failed (exit 2). Nothing was pushed unless the message says so."""


@dataclass
class ShipDeps:
    run: Run
    clock: Callable[[], datetime]
    rand: Callable[[], str]
    uuid_factory: Callable[[], object]
    env: Mapping[str, str]
    remote_ck: str = "ck"
    sessions_root: Optional[Path] = None  # None -> the default session store


@dataclass(frozen=True)
class ShipOptions:
    work_id: Optional[str] = None
    dry_run: bool = False


@dataclass
class ShipResult:
    repo: str
    branch: str
    head_sha: str
    pr: Optional[int] = None
    dry_run: bool = False
    payload: Optional[dict] = None
    note: str = ""
    steps: List[str] = field(default_factory=list)


def branch_work_id(branch: str) -> Optional[str]:
    """A generated work id (`w-YYYYMMDD-xxxxxx`) written inside the branch name, if any."""
    match = _GENERATED_ID.search(branch)
    return match.group(0) if match and workid.valid_work_id(match.group(0)) else None


def _session_work_id(deps: ShipDeps, repo: str) -> Optional[str]:
    sid = deps.env.get("CLAUDE_CODE_SESSION_ID", "")
    if not SESSION_ID_RE.fullmatch(sid):
        return None
    root = deps.sessions_root if deps.sessions_root is not None else default_root()
    rec = SessionStore(root, deps.clock).load(sid)
    return rec.work_id if rec is not None and rec.repo == repo else None


def _work_id(opts: ShipOptions, deps: ShipDeps, repo: str, branch: str) -> str:
    if workid.valid_work_id(opts.work_id):
        return str(opts.work_id)
    return workid.resolve(deps.env, branch_work_id(branch), _session_work_id(deps, repo),
                          deps.clock(), deps.rand)[0]


def _docs_changed(vcs: Vcs, trunk: str) -> Optional[DocsDiff]:
    try:
        return vcs.docs_diff(f"origin/{trunk}")
    except VcsError:
        return None  # judge refuses scope none without a diff


def _receipt_check(vcs: Vcs, head: str, trunk: str) -> None:
    common = vcs.common_dir()
    try:
        newest = receipt.newest_other(common, head)
    except FileNotFoundError:
        newest = None
    rec = receipt.load(common, head)
    changed = _docs_changed(vcs, trunk) if rec is not None and rec.scope == "none" else None
    verdict = receipt.judge(rec, head, newest, changed=changed)
    if not verdict.ok:
        raise ShipRefused(f"{verdict.reason}; run `ck receipt` first")


def _pick_pr(vcs: Vcs, branch: str) -> Optional[PrInfo]:
    try:
        prs = vcs.pr_list(branch)
    except VcsError as exc:
        raise ShipRefused(f"cannot read pull requests: {exc}") from exc
    for pr in prs:
        if pr.state == "open":
            return pr
    for pr in prs:
        if pr.state in ("merged", "closed"):
            raise ShipRefused(f"PR #{pr.number} is {pr.state}; open a new branch")
    return None


def _checks(vcs: Vcs, cfg: Config, deps: ShipDeps, head: str,
            branch: str) -> Tuple[str, Transport, Optional[PrInfo]]:
    repo = workid.repo_name(vcs.cwd, lambda _cwd: vcs.origin_url())
    if repo is None or repo not in cfg.trunk:
        raise ShipRefused("repo not in the queue config")
    try:
        transport = make_transport(cfg, deps.run, deps.clock, deps.uuid_factory, deps.remote_ck)
    except TransportError as exc:
        raise ShipRefused(str(exc)) from exc
    if branch == "HEAD":
        raise ShipRefused("detached HEAD: check out a branch first")
    if branch == cfg.trunk[repo]:
        raise ShipRefused(f"{branch} is the trunk; ship a feature branch")
    if vcs.dirty():
        raise ShipRefused("working tree has uncommitted changes")
    _receipt_check(vcs, head, cfg.trunk[repo])
    return repo, transport, _pick_pr(vcs, branch)


def _precheck_payload(cfg: Config, deps: ShipDeps, repo: str, head: str, work_id: str) -> None:
    probe = {"repo": repo, "machine": cfg.role, "work_id": work_id, "head_sha": head,
             "pr": 1, "title": "pending"}
    try:
        validate_enqueue(probe, cfg, deps.clock())
    except ValueError as exc:
        raise ShipRefused(f"enqueue payload rejected before push: {exc}") from exc


def _publish(vcs: Vcs, cfg: Config, repo: str, branch: str, pr: Optional[PrInfo]) -> PrInfo:
    vcs.push(branch)
    if pr is None:
        vcs.pr_create(branch, cfg.trunk[repo])
        pr = _pick_pr(vcs, branch)
        if pr is None:
            raise ShipRefused("pushed, but no open PR was found after `gh pr create`")
    return pr


def _payload(cfg: Config, repo: str, work_id: str, pr: PrInfo) -> dict:
    data = {"repo": repo, "pr": pr.number, "head_sha": pr.head_sha, "machine": cfg.role,
            "work_id": work_id, "title": pr.title}
    if pr.author:
        data["author"] = pr.author
    if pr.base:
        data["base"] = pr.base
    return data


def ship(vcs: Vcs, cfg: Config, deps: ShipDeps, opts: ShipOptions) -> ShipResult:
    try:
        return _ship(vcs, cfg, deps, opts)
    except VcsError as exc:
        raise ShipRefused(str(exc)) from exc


def _ship(vcs: Vcs, cfg: Config, deps: ShipDeps, opts: ShipOptions) -> ShipResult:
    head, branch = vcs.head_sha(), vcs.branch()
    repo, transport, pr = _checks(vcs, cfg, deps, head, branch)
    work_id = _work_id(opts, deps, repo, branch)
    _precheck_payload(cfg, deps, repo, head, work_id)
    out = ShipResult(repo=repo, branch=branch, head_sha=head, dry_run=opts.dry_run)
    out.steps = ["push " + branch]
    if pr is None:
        out.steps.append("open PR against " + cfg.trunk[repo])
    out.steps.append("enqueue")
    if opts.dry_run:
        out.pr = pr.number if pr else None
        out.note = "dry run: checks passed, nothing pushed"
        return out
    pr = _publish(vcs, cfg, repo, branch, pr)
    out.pr = pr.number
    if pr.head_sha != head:
        raise ShipRefused(f"pushed, but PR #{pr.number} head is {pr.head_sha[:7]}, not {head[:7]}")
    out.payload = _payload(cfg, repo, work_id, pr)
    try:
        validate_enqueue(out.payload, cfg, deps.clock())
        out.note = transport.send(out.payload)
    except (ValueError, TransportError) as exc:
        raise ShipRefused(f"pushed, PR #{pr.number} is open, enqueue failed: {exc}") from exc
    return out
