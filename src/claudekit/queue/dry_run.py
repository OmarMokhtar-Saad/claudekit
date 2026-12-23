"""PR dry run: test one PR's pinned commit on the Pro. Never writes a batch, never lands."""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Sequence

from claudekit.queue import batch as bt
from claudekit.queue import eligibility as el
from claudekit.queue import outage, runner_args, staging
from claudekit.queue.checks import iso_utc
from claudekit.queue.dispatch_config import DispatchConfig
from claudekit.queue.dispatch_ports import Forge, ForgeError, OraclePort, ProPort, StagingGit
from claudekit.queue.dispatch_reconcile import Verdict, Waits, judge, judge_building, pro_answers
from claudekit.queue.dry_run_store import DryRunStore, Record
from claudekit.queue.github_surface import GhApi
from claudekit.queue.oracle_hold import idle
from claudekit.queue.pro_client import ProUnreachable
from claudekit.queue.reaper import ReaperGit
from claudekit.queue.runner_retry import MAX_RETRY
from claudekit.queue.schema_types import TERMINAL, Batch, Entry, Queue
from claudekit.queue.staging_git import StagingGitError
from claudekit.queue.store import Store

HOLDING = ("building", "testing")
MAX_TRIES = 3
BODY_MARKER = "<!-- ck-queue-dry-run -->"  # not the surface's marker: it must not adopt this
MAX_LISTED = 20


def _ids(result: Record, key: str) -> List[str]:
    """Test ids from a Pro result; anything else never reaches the comment."""
    raw = result.get(key)
    return [t for t in raw if runner_args.is_test_id(t)] if isinstance(raw, list) else []


def _result(verdict: str, reason: str = "", raw: Optional[Record] = None) -> Record:
    raw = raw or {}
    return {"verdict": verdict, "reason": reason,
            "failed_tests": _ids(raw, "failed_tests")[:MAX_LISTED],
            "waived": _ids(raw, "quarantined_failed")[:MAX_LISTED],
            "flaky": _ids(raw, "flaky_tests")[:MAX_RETRY]}


def _body(run: Record) -> str:
    result = run["result"]
    lines = [BODY_MARKER, f"**ck-queue dry run**: {result['verdict']}",
             f"- Head: `{run['head_sha']}`", f"- Base: `{run['base_sha'] or 'none'}`"]
    if result["reason"]:
        lines.append(f"- Reason: {result['reason']}")
    for key, label in (("failed_tests", "Failed"), ("waived", "Waived"), ("flaky", "Flaky")):
        if result[key]:
            lines.append(f"- {label}: " + ", ".join(f"`{t}`" for t in result[key]))
    return "\n".join(lines)


@dataclass
class DryRunDeps:
    cfg: DispatchConfig
    store: Store
    runs: DryRunStore
    forge: Forge
    git_for: Callable[[str], StagingGit]
    pro: ProPort
    clock: Callable[[], datetime]
    uuid: Callable[[], str]
    allow_paths: Callable[[str], Sequence[str]] = lambda repo: ()
    reaper_for: Optional[Callable[[str], ReaperGit]] = None  # None = keep branches
    api: Optional[GhApi] = None  # None = no comment
    oracle: Optional[OraclePort] = None


@dataclass
class _Ctx:
    repo: str
    slug: str
    request: Record
    batch_id: str
    nonce: str
    report: Any


class DryRun:
    """Same shape as ``OraclePort``: ``holds_runner`` and ``step``."""

    def __init__(self, deps: DryRunDeps) -> None:
        self.d = deps

    def holds_runner(self, repo: str) -> bool:
        run = self.d.runs.load_run(repo)
        return run is not None and run.get("state") in HOLDING

    def step(self, repo: str, repo_cfg: Any, report: Any, allow_start: bool = True) -> None:
        run = self.d.runs.load_run(repo)
        if run is not None:  # one run per repo, until reported; pause and outage do not stop it
            self._follow(repo, repo_cfg.slug, run, report)
        elif allow_start:
            self._start(repo, repo_cfg.slug, report)

    def _start(self, repo: str, slug: str, report: Any) -> None:
        pending = self.d.runs.requests(repo)
        if not pending:
            return
        queue = self.d.store.load(repo)
        if not idle(queue, 1) or outage.is_open(queue):
            return
        if self.d.oracle is not None and self.d.oracle.holds_runner(repo):
            return
        batch_id, nonce = bt.make_ids(self.d.clock(), self.d.uuid)
        if not pro_answers(self.d.pro, batch_id):
            return
        ctx = _Ctx(repo, slug, pending[0], batch_id, nonce, report)
        head = ctx.request["head_sha"]
        try:
            facts = self.d.forge.facts(slug, [ctx.request["pr"]]).get(ctx.request["pr"])
        except ForgeError:
            facts = None
        if facts is None:
            self._count(ctx, "no_facts")
            return
        entry = self._entry(queue, ctx)
        ready = dataclasses.replace(facts, draft=False)  # a draft may be dry-run
        cfg = self.d.cfg
        rules = el.Rules(cfg.owner_login, cfg.bot_login, cfg.max_diff_lines, cfg.max_diff_files)
        reason = el.evaluate(entry, ready, queue.trunk, rules)
        try:
            if reason is None:
                git = self.d.git_for(repo)
                base = git.fetch_trunk(queue.trunk)
                if git.fetch_pr(entry.pr) != head:
                    self._count(ctx, "git_failed")
                    return
                heavy = el.Heavy(git.diff(base, head), tuple(self.d.allow_paths(repo)))
                reason = el.evaluate(entry, ready, queue.trunk, rules, heavy)
            if reason is not None:
                self._refuse(ctx, reason)
                return
            built = staging.build(self.d.git_for(repo), queue.trunk, [(entry.pr, head)],
                                  batch_id, push=True)
        except StagingGitError:
            self._delete_branch(ctx, None)
            self._count(ctx, "git_failed")
            return
        if built.conflicts:
            self._delete_branch(ctx, None)
            self._refuse(ctx, "merge_conflict")
        elif built.moved:
            self._count(ctx, "git_failed")
        else:
            self._launch(ctx, base, built.staging_sha)

    def _entry(self, queue: Queue, ctx: _Ctx) -> Entry:
        """The pinned commit as an entry; only a live queue entry lends its typed approval."""
        pr = ctx.request["pr"]
        approved = next((e.approved_sha for e in queue.entries
                         if e.pr == pr and e.state not in TERMINAL), None)
        return Entry(pr=pr, title="dry run", author="", head_sha=ctx.request["head_sha"],
                     base=queue.trunk, work_id="dry-run", machine="",
                     enqueued_at=iso_utc(self.d.clock()), approved_sha=approved)

    def _record(self, ctx: _Ctx, state: str, **kw: Any) -> Record:
        now = iso_utc(self.d.clock())
        record: Dict[str, Any] = {k: ctx.request[k] for k in
                                  ("pr", "requested_at", "tries", "losses", "head_sha")}
        record.update(id=ctx.batch_id, nonce=ctx.nonce, base_sha="", staging_sha="",
                      state=state, started_at=now, fresh_at=None, post_tries=0, result=None)
        record.update(kw)
        return record

    def _drop_request(self, ctx: _Ctx) -> None:
        r = ctx.request
        self.d.runs.drop_request(ctx.repo, r["pr"], r["requested_at"], r["head_sha"])

    def _refuse(self, ctx: _Ctx, reason: str) -> None:
        record = self._record(ctx, "done", result=_result("refused", reason))
        self.d.runs.save_run(ctx.repo, record)
        self._drop_request(ctx)
        ctx.report.notes.append(f"dry_run_refused:{ctx.request['pr']}:{reason}")

    def _count(self, ctx: _Ctx, reason: str) -> None:
        """One more failed try; the third refuses with ``reason``."""
        ctx.request = {**ctx.request, "tries": int(ctx.request.get("tries", 0)) + 1}
        if ctx.request["tries"] >= MAX_TRIES:
            self._refuse(ctx, reason)
        else:
            self.d.runs.put_back(ctx.request)

    def _launch(self, ctx: _Ctx, base_sha: str, staging_sha: str) -> None:
        run = self._record(ctx, "building", base_sha=base_sha, staging_sha=staging_sha)
        self.d.runs.save_run(ctx.repo, run)  # saved first: a lost reply is adopted by the poll
        self._drop_request(ctx)
        try:
            kind = self.d.pro.start(ctx.batch_id, staging_sha, ctx.nonce).get("kind")
        except ProUnreachable:
            return  # stays "building"
        if kind == "ok":
            self.d.runs.save_run(ctx.repo, {**run, "state": "testing"})
            ctx.report.notes.append(f"dry_run_started:{ctx.request['pr']}")
            return
        self.d.runs.drop_run(ctx.repo)
        self._delete_branch(ctx, staging_sha)
        if kind == "busy":
            self.d.runs.put_back(ctx.request)
        else:
            self._count(ctx, "start_refused")

    def _follow(self, repo: str, slug: str, run: Record, report: Any) -> None:
        request = {k: run[k] for k in ("pr", "requested_at", "tries", "losses", "head_sha")}
        ctx = _Ctx(repo, slug, {**request, "repo": repo}, run["id"], run["nonce"], report)
        if run["state"] in HOLDING:
            self._poll(ctx, run)
        if run["state"] == "done":
            self._report(ctx, run)

    def _poll(self, ctx: _Ctx, run: Record) -> None:
        """One status read. ``run`` is updated in place and saved, unless the run was lost."""
        batch = Batch(id=ctx.batch_id, base_sha=run["base_sha"], staging_sha=run["staging_sha"],
                      members=[], state=run["state"], nonce=ctx.nonce,
                      started_at=run["started_at"], worktree="")
        try:
            reply: Optional[Record] = self.d.pro.status(ctx.batch_id, ctx.nonce)
        except ProUnreachable:
            reply = None
        now = self.d.clock()
        waits = Waits(self.d.cfg.heartbeat_s, self.d.cfg.unreachable_cap_s)
        decide = judge_building if run["state"] == "building" else judge
        verdict: Verdict = decide(batch, reply, run["fresh_at"], now, waits)
        if verdict.kind == "lost":
            self._lost(ctx, run)
            return
        if verdict.fresh:  # only then: error replies must not postpone the caps
            run["fresh_at"] = iso_utc(now)
        if verdict.kind == "started":
            run["state"] = "testing"
        elif verdict.kind in ("green", "red"):
            run.update(state="done", result=_result(verdict.kind, raw=verdict.result))
        self.d.runs.save_run(ctx.repo, run)

    def _lost(self, ctx: _Ctx, run: Record) -> None:
        """Every loss counts, charged or not, so the retry is bounded."""
        try:
            self.d.pro.cancel(ctx.batch_id)  # best effort: the runner may be gone
        except ProUnreachable:
            pass
        ctx.request["losses"] = int(run.get("losses", 0)) + 1
        ctx.report.notes.append(f"dry_run_lost:{ctx.request['pr']}")
        if ctx.request["losses"] >= MAX_TRIES:
            run.update(state="done", losses=ctx.request["losses"],
                       result=_result("error", "runner_lost"))
            self.d.runs.save_run(ctx.repo, run)
            return
        self.d.runs.put_back(ctx.request)
        self.d.runs.drop_run(ctx.repo)
        self._delete_branch(ctx, run["staging_sha"])

    def _report(self, ctx: _Ctx, run: Record) -> None:
        """One new PR comment; a gh failure keeps the run for the next tick, three times."""
        pr = ctx.request["pr"]
        if self.d.api is not None:
            try:
                self.d.api.call(["api", "-X", "POST", f"repos/{ctx.slug}/issues/{pr}/comments",
                                 "-f", f"body={_body(run)}"])
            except ForgeError:
                run["post_tries"] += 1
                if run["post_tries"] < MAX_TRIES:
                    self.d.runs.save_run(ctx.repo, run)
                    return
                ctx.report.notes.append(f"dry_run_comment_dropped:{pr}")
        print(f"dry-run {ctx.repo}#{pr}: {run['result']['verdict']}", flush=True)
        self.d.runs.drop_run(ctx.repo)
        self._delete_branch(ctx, run["staging_sha"] or None)

    def _delete_branch(self, ctx: _Ctx, sha: Optional[str]) -> None:
        """Best effort. ``sha`` None: nothing was pushed, only the local branch may exist."""
        if self.d.reaper_for is None:
            return
        try:
            reaper, branch = self.d.reaper_for(ctx.repo), f"queue/batch-{ctx.batch_id}"
            if sha is not None and reaper.remote_tip(branch) == sha:
                reaper.delete_remote(branch)
            if branch in reaper.local_branches():
                reaper.delete_local(branch)
        except Exception as exc:  # a leftover branch is the reaper's job
            ctx.report.notes.append(f"dry_run_branch_kept:{type(exc).__name__}")
