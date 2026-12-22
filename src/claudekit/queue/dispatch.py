"""One dispatcher tick: ingest, facts, promote, reconcile, build and start, stats, board."""
from __future__ import annotations

import fcntl
import os
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

from claudekit.queue import batch as bt
from claudekit.queue import eligibility as el
from claudekit.queue import staging
from claudekit.queue.bisect import Bisector
from claudekit.queue.checks import append_event, iso_utc
from claudekit.queue.dispatch_config import DispatchConfig, effective_cap
from claudekit.queue.dispatch_follow import LandPort, alerts_step, follow_up, keeps_would_land
from claudekit.queue.dispatch_ports import (
    Forge,
    ForgeError,
    OraclePort,
    PrFacts,
    ProPort,
    StagingGit,
)
from claudekit.queue.dispatch_reconcile import Reconciler, Waits, pro_answers
from claudekit.queue.dispatch_stats import load_times, record_time, refresh
from claudekit.queue.github_surface import GithubSurface
from claudekit.queue.handlers import HANDLERS
from claudekit.queue.inbox import Inbox
from claudekit.queue.pro_client import ProUnreachable
from claudekit.queue.reaper import ReaperGit
from claudekit.queue.schema_types import Entry, Queue
from claudekit.queue.store import Store


@dataclass
class Deps:
    cfg: DispatchConfig
    store: Store
    inbox: Inbox
    forge: Forge
    git_for: Callable[[str], StagingGit]
    pro: ProPort
    clock: Callable[[], datetime]
    uuid: Callable[[], str]
    render_board: Callable[[], None] = lambda: None
    allow_paths: Callable[[str], Sequence[str]] = lambda repo: ()
    reaper_for: Optional[Callable[[str], ReaperGit]] = None  # None = skip reaping
    oracle: Optional[OraclePort] = None  # None = no G1 oracle
    lander: Optional[LandPort] = None  # None = never land (dispatch.land 0)
    handlers: Mapping[str, Callable[..., Any]] = field(default_factory=lambda: HANDLERS)
    github: Optional[GithubSurface] = None  # None = no GitHub status, label or comment


@dataclass
class TickReport:
    repo: str
    status: str = "ok"  # ok | locked | forge_error
    ingested: int = 0
    promoted: List[int] = field(default_factory=list)
    outcome: str = "idle"
    started: Optional[str] = None
    notes: List[str] = field(default_factory=list)


def _note(entry: Entry, queue: Queue, state: str, text: str, now: datetime) -> None:
    if not entry.events or entry.events[-1].note != text or entry.state != state:
        append_event(queue, entry, state, text, now)


class Dispatcher:
    def __init__(self, deps: Deps) -> None:
        self.d = deps

    def _rules(self, queue: Queue) -> el.Rules:
        cfg = self.d.cfg
        landed = frozenset(m["head_sha"] for b in queue.batches if b.state == "would_land"
                           for m in b.members)
        return el.Rules(cfg.owner_login, cfg.bot_login, cfg.max_diff_lines, cfg.max_diff_files,
                        landed)

    def _heavy(self, repo: str, trunk: str, entry: Entry) -> Optional[el.Heavy]:
        git = self.d.git_for(repo)
        base = git.fetch_trunk(trunk)
        if git.fetch_pr(entry.pr) != entry.head_sha:
            return None
        return el.Heavy(git.diff(base, entry.head_sha), tuple(self.d.allow_paths(repo)))

    def _actor(self, slug: str, pr: int) -> Callable[[str], Optional[str]]:
        return lambda label: self.d.forge.label_actor(slug, pr, label)

    def _judge(self, repo: str, queue: Queue, slug: str, facts: Dict[int, PrFacts]) -> list:
        """I/O phase: one verdict per queued/ready entry, no store access."""
        rules, out = self._rules(queue), []
        busy = {m["pr"] for b in queue.batches if b.state in bt.ACTIVE for m in b.members}
        for e in queue.entries:
            f = facts.get(e.pr)
            if f is None or e.pr in busy or not (
                    e.state in ("queued", "ready") or (e.state, f.state) == ("failed", "merged")):
                continue
            verdict = el.accepted_labels(e, f, rules, self._actor(slug, e.pr))
            if e.batch_id:  # a would_land member only needs the open check
                reason = "not_open" if f.state != "open" else None
            else:
                reason = el.evaluate(e, f, queue.trunk, rules)
                if reason is None and e.state == "queued":
                    heavy = self._heavy(repo, queue.trunk, e)
                    reason = el.evaluate(e, f, queue.trunk, rules, heavy) if heavy else "head_moved"
            out.append((e.pr, e.head_sha, e.state, f, verdict, reason))
        return out

    def _apply_judged(self, queue: Queue, judged: list, now: datetime) -> List[int]:
        by_pr = {e.pr: e for e in queue.entries}
        promoted: List[int] = []
        for pr, head, state, f, verdict, reason in judged:
            e = by_pr.get(pr)
            if e is None or (e.head_sha, e.state) != (head, state):
                continue  # changed since the snapshot
            e.labels = [lb for lb in e.labels if lb == bt.NEEDS_OWNER] + list(verdict.labels)
            for lb in verdict.dropped:
                _note(e, queue, e.state, f"label {lb} dropped: untrusted actor", now)
            if f.state != "open":
                e.batch_id = None
                if f.state == "merged":
                    e.merged_at, e.failure_reason = iso_utc(now), None
                    e.labels = [lb for lb in e.labels if lb != bt.NEEDS_OWNER]
                append_event(queue, e, "merged" if f.state == "merged" else "cancelled",
                             f"PR {f.state} on the forge", now)
            elif reason is None and state == "queued":
                e.ready_at, e.failure_reason = iso_utc(now), None
                append_event(queue, e, "ready", "passed the fast checks", now)
                promoted.append(pr)
            elif reason is not None and state == "ready" and not e.batch_id:
                e.ready_at, e.batch_id = None, None
                append_event(queue, e, "queued", f"back to queued: {reason}", now)
            elif reason is not None and el.reason_code(reason) in ("protected_paths",
                                                                    "diff_too_large",
                                                                    "secret_scan"):
                if e.failure_reason != el.reason_code(reason):
                    e.failure_reason = el.reason_code(reason)
                    append_event(queue, e, "queued", f"not eligible: {reason}", now)
        return promoted

    def _build(self, repo: str, cap: int, report: TickReport) -> None:
        snap = self.d.store.load(repo)
        if snap.paused or bt.active_batch(snap) is not None or Bisector.pending(snap):
            return
        if self.d.oracle is not None and self.d.oracle.holds_runner(repo):
            return
        if bt.should_linger(snap, (), cap, self.d.cfg.batch_linger_s, self.d.clock()):
            return
        picked = bt.select(snap, (), cap)
        if not picked:
            return
        now = self.d.clock()
        batch_id, nonce = bt.make_ids(now, self.d.uuid)
        if not pro_answers(self.d.pro, batch_id):
            report.notes.append("pro_unreachable")
            return
        git = self.d.git_for(repo)
        base = git.fetch_trunk(snap.trunk)
        res = staging.build(git, snap.trunk,
                            [(e.pr, e.head_sha) for e in picked], batch_id, push=True)
        members = [e for e in picked if e.pr in res.merged]
        with self.d.store.transaction(repo) as queue:
            live = {e.pr: e for e in queue.entries}
            if res.conflicts:
                bt.apply_conflicts(queue, [p for p in res.conflicts if live[p].state == "ready"], now)
            ok = members and all(live[e.pr].state == "ready" and live[e.pr].batch_id is None
                                 and live[e.pr].head_sha == e.head_sha for e in members)
            if not ok:
                return
            bt.new_batch(queue, [live[e.pr] for e in members], base, res.staging_sha, batch_id,
                         nonce, "", now)
        self._start(repo, batch_id, res.staging_sha, nonce, report)

    def _start(self, repo: str, batch_id: str, sha: str, nonce: str, report: TickReport) -> None:
        try:
            reply: Optional[Dict[str, Any]] = self.d.pro.start(batch_id, sha, nonce)
        except ProUnreachable:
            reply = None  # unknown: it may have started, so the batch stays `building`
        if reply is None:
            report.notes.append("start_unreachable")
            return
        now = self.d.clock()
        with self.d.store.transaction(repo) as queue:
            batch = bt.find_batch(queue, batch_id)
            if batch is None or batch.state != "building":
                return
            if reply.get("kind") == "ok":
                bt.apply_started(queue, batch, now)
                report.started = batch_id
            else:
                bt.apply_busy(queue, batch, now, "runner busy, retry next tick"
                              if reply.get("kind") == "busy" else "runner refused the start")

    def tick(self, repo: str) -> TickReport:
        report = TickReport(repo)
        cfg, now = self.d.cfg, self.d.clock()
        cfg.state_dir.mkdir(parents=True, exist_ok=True)
        fd = os.open(cfg.state_dir / ".dispatch.lock", os.O_CREAT | os.O_RDWR, 0o600)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                report.status = "locked"
                return report
            self._tick(repo, report, now)
        finally:
            os.close(fd)
        return report

    def _tick(self, repo: str, report: TickReport, now: datetime) -> None:
        cfg, store = self.d.cfg, self.d.store
        repo_cfg = cfg.repos.get(repo)
        if repo_cfg is None:
            report.status = "unconfigured"
            return
        report.ingested = self.d.inbox.ingest(store, self.d.handlers)["ingested"]
        snap = store.load(repo)
        try:
            facts = self.d.forge.facts(repo_cfg.slug, [e.pr for e in snap.entries])
        except ForgeError as exc:
            report.status = f"forge_error:{exc.reason}"
            with store.transaction(repo) as queue:
                queue.stats.last_tick_at = iso_utc(now)
            return
        judged = self._judge(repo, snap, repo_cfg.slug, facts)
        with store.transaction(repo) as queue:
            report.promoted = self._apply_judged(queue, judged, now)
        waits, times_root = Waits(cfg.heartbeat_s, cfg.unreachable_cap_s), cfg.state_dir
        out = Reconciler(store, self.d.pro, self.d.clock, waits,
                         lambda s: record_time(times_root, s)).run(repo)
        report.outcome = out.kind
        follow_up(self.d, repo, repo_cfg, report)
        times = load_times(cfg.state_dir)
        cap = effective_cap(cfg.batch_cap, store.load(repo).stats.median_suite_s or cfg.seed_suite_s)
        if out.kind in ("idle", "green", "red", "lost"):
            self._build(repo, cap, report)
        with store.transaction(repo) as queue:
            refresh(queue, self.d.clock(), times, cfg.setup_s, cfg.seed_suite_s, cap,
                    count_would_land=keeps_would_land(self.d, repo, repo_cfg))
        alerts_step(self.d, repo, repo_cfg, report)
        self._github(repo, repo_cfg.slug, report)
        try:
            self.d.render_board()
        except Exception as exc:  # the board is cosmetic; never lose the tick over it
            report.notes.append(f"board_failed:{type(exc).__name__}")

    def _github(self, repo: str, slug: str, report: TickReport) -> None:
        """GitHub surface after the state change; a failure is only a note, never a block."""
        if self.d.github is None:
            return
        try:
            self.d.github.step(repo, slug, self.d.store.load(repo), self.d.clock(),
                               report.notes.append)
        except Exception as exc:
            report.notes.append(f"github_failed:{type(exc).__name__}")

    def plan(self, repo: str) -> Dict[str, Any]:
        """Dry run: the batch the next tick would build. Reads only; no store write, no push."""
        cfg = self.d.cfg
        snap = self.d.store.load(repo)
        repo_cfg = cfg.repos.get(repo)
        facts = self.d.forge.facts(repo_cfg.slug if repo_cfg else repo, [e.pr for e in snap.entries])
        rules = self._rules(snap)
        cap = effective_cap(cfg.batch_cap, snap.stats.median_suite_s or cfg.seed_suite_s)
        picked: List[Entry] = []
        excluded: List[Dict[str, Any]] = []
        for e in bt.select(snap, (), 10_000_000):
            f = facts.get(e.pr)
            heavy = self._heavy(repo, snap.trunk, e) if f is not None else None
            reason = ("not_open" if f is None else "head_moved" if heavy is None
                      else el.evaluate(e, f, snap.trunk, rules, heavy))
            if reason is not None:
                excluded.append({"pr": e.pr, "reason": el.reason_code(reason)})
            elif len(picked) < cap:
                picked.append(e)
        out: Dict[str, Any] = {"repo": repo, "trunk": snap.trunk, "base_sha": None, "cap": cap,
                               "batch": None, "excluded": excluded, "conflicts": [],
                               "blocked": "bisecting" if Bisector.pending(snap) else None}
        if self.d.github is not None:
            out["github_calls"] = self.d.github.plan(
                repo, repo_cfg.slug if repo_cfg else repo, snap, self.d.clock())
        if not picked or out["blocked"]:
            return out
        git = self.d.git_for(repo)
        base = git.fetch_trunk(snap.trunk)
        batch_id, _nonce = bt.make_ids(self.d.clock(), self.d.uuid)
        res = staging.build(git, snap.trunk, [(e.pr, e.head_sha) for e in picked], batch_id,
                            push=False)
        out["base_sha"] = base
        out["conflicts"] = [{"pr": p} for p in res.conflicts]
        out["excluded"] = excluded + [{"pr": p, "reason": "head_moved"} for p in res.moved]
        if res.merged:
            heads = {e.pr: e.head_sha for e in picked}
            out["batch"] = {"id": batch_id, "base_sha": base, "staging_sha": res.staging_sha,
                            "members": [{"pr": p, "head_sha": heads[p]} for p in res.merged]}
        return out
