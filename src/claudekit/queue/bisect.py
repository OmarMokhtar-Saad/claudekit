"""Bisect driver: one step per tick over a red multi-member batch (state ``bisecting``).

Reruns the failed tests on the parent, then on growing member prefixes built on the parent's
base, until the culprit is known. Progress is a cache (sidecar); every run identity is derived.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Protocol, Sequence, Tuple

from claudekit.queue import batch as bt
from claudekit.queue import outage
from claudekit.queue.bisect_apply import apply_abort, apply_culprit, apply_flaky
from claudekit.queue.bisect_state import BisectState, StateStore, derive, fit_tests, probe_id
from claudekit.queue.checks import iso_utc
from claudekit.queue.dispatch_ports import StagingGit
from claudekit.queue.dispatch_reconcile import Waits
from claudekit.queue.pro_client import ProUnreachable
from claudekit.queue.schema_types import Batch, Entry, Queue
from claudekit.queue.staging_git import StagingGitError
from claudekit.queue.store import Store

RERUNS = 3
BRANCH = "queue/batch-"


class FailingPort(Protocol):
    def failing(self, batch_id: str, sha: str, nonce: str, tests: Sequence[str]) -> Dict[str, Any]: ...

    def status(self, batch_id: str, nonce: Optional[str] = None) -> Dict[str, Any]: ...


@dataclass(frozen=True)
class StepResult:
    kind: str  # idle | wait | flaky | culprit | aborted
    batch_id: Optional[str] = None
    runs: int = 0


@dataclass(frozen=True)
class _Run:
    batch_id: str
    sha: str
    nonce: str


class _Abort(Exception):
    def __init__(self, why: str, charge: bool = True, fault: bool = False) -> None:
        super().__init__(why)
        self.charge, self.fault = charge, fault  # fault: the runner, not the members


class Bisector:
    def __init__(self, store: Store, pro: FailingPort, git: StagingGit, state: StateStore,
                 clock: Callable[[], datetime], waits: Waits) -> None:
        self.store, self.pro, self.git, self.state = store, pro, git, state
        self.clock, self.waits = clock, waits

    @staticmethod
    def pending(queue: Queue) -> bool:
        return any(b.state == "bisecting" for b in queue.batches)

    def probe_branches(self, batch: Batch) -> List[Tuple[str, Optional[str]]]:
        """(branch, sha) of every probe id that may exist; sha only while the sidecar knows it."""
        saved = self.state.load(batch.id)
        size = len(batch.members)
        tries = saved.build_try if saved else size
        out: List[Tuple[str, Optional[str]]] = []
        for k in range(1, size):
            for t in range(1, max(tries, 1) + 1):
                pid = probe_id(batch.id, k, t)
                known = saved is not None and (k, t) == (saved.step, saved.build_try)
                out.append((BRANCH + pid, saved.probe_sha if known and saved else None))
        return out

    def step(self, repo: str) -> StepResult:
        snap = self.store.load(repo)
        parent = next((b for b in snap.batches if b.state == "bisecting"), None)
        if parent is None:
            return StepResult("idle")
        members, now = bt.members_of(snap, parent), self.clock()
        state = self.state.load(parent.id) or BisectState(parent.id, tests=_tests(parent, members))
        if bt.has_gone_member(snap, parent):
            return self._abort(repo, parent, state, now, _Abort("member gone", charge=False))
        if bt.has_moved_member(snap, parent):
            return self._abort(repo, parent, state, now, _Abort("head changed", charge=False))
        if not members:
            return self._abort(repo, parent, state, now, _Abort("no members"))
        if len(members) == 1:
            return self._culprit(repo, parent, 0, members[0].failed_tests, state, now, 0)
        if not state.tests:
            return self._abort(repo, parent, state, now, _Abort("no failed tests to rerun"))
        try:
            return self._advance(repo, parent, members, state, now)
        except (_Abort, StagingGitError) as exc:
            return self._abort(repo, parent, state, now, exc)

    def _advance(self, repo: str, parent: Batch, members: List[Entry], state: BisectState,
                 now: datetime) -> StepResult:
        if state.phase == "prefix" and state.probe_sha is None:
            self._build_probe(parent, state)
        run = _run_of(parent, state)
        if not state.started:
            return self._start(parent, state, run, now)
        try:
            reply = self.pro.status(run.batch_id, None)
        except ProUnreachable:
            return self._unreachable(parent, state, now)
        fail = reply.get("failing") if reply.get("kind") == "ok" else None
        if not (isinstance(fail, dict) and fail.get("nonce") == run.nonce
                and fail.get("sha") == run.sha):
            return self._quiet(parent, state, now)
        state.fresh_at = iso_utc(now)
        if fail.get("state") == "lost":
            raise _Abort("run lost", fault=True)
        raw = fail.get("result")
        if fail.get("state") != "done" or not isinstance(raw, dict):
            self.state.save(state)
            return StepResult("wait", parent.id, _runs(state))
        return self._complete(repo, parent, members, state, raw, now)

    def _start(self, parent: Batch, state: BisectState, run: _Run, now: datetime) -> StepResult:
        try:
            reply = self.pro.failing(run.batch_id, run.sha, run.nonce, state.tests)
        except ProUnreachable:
            return self._unreachable(parent, state, now)
        state.fresh_at = iso_utc(now)
        if reply.get("kind") == "busy":
            self.state.save(state)
            return StepResult("wait", parent.id, _runs(state))
        if reply.get("kind") != "ok":
            raise _Abort("failing refused", fault=True)
        state.started = True
        self.state.save(state)
        return StepResult("wait", parent.id, _runs(state))

    def _unreachable(self, parent: Batch, state: BisectState, now: datetime) -> StepResult:
        """No reply proves nothing: wait, and give up uncharged only past the cap."""
        if state.fresh_at is None:
            state.fresh_at = iso_utc(now)
            self.state.save(state)
        last = bt.parse_iso(state.fresh_at) or now
        if (now - last).total_seconds() > self.waits.unreachable_cap_s:
            raise _Abort("pro unreachable", charge=False)
        return StepResult("wait", parent.id, _runs(state))

    def _quiet(self, parent: Batch, state: BisectState, now: datetime) -> StepResult:
        last = bt.parse_iso(state.fresh_at) or now
        if (now - last).total_seconds() > self.waits.heartbeat_s:
            raise _Abort("no fresh reply from the runner", fault=True)
        return StepResult("wait", parent.id, _runs(state))

    def _complete(self, repo: str, parent: Batch, members: List[Entry], state: BisectState,
                  result: Dict[str, Any], now: datetime) -> StepResult:
        if result.get("suspended") is True:
            state.started = False
            self.state.save(state)
            return StepResult("wait", parent.id, _runs(state))
        if result.get("infra_fault") is True:
            raise _Abort("runner infrastructure fault", fault=True)
        passed = result.get("exit") == 0
        found = result.get("failed_tests")
        failed = [t for t in found if isinstance(t, str)] if isinstance(found, list) else state.tests
        if state.phase == "rerun":
            state.reruns.append(0 if passed else 1)
            if passed and state.step >= RERUNS:
                return self._finish(repo, parent, state, "flaky",
                                    lambda q, b: apply_flaky(q, b, now), len(state.reruns))
            if passed:
                state.step += 1
            else:
                state.phase, state.step = "prefix", 1
        else:
            k = state.step
            if not passed or k >= len(members) - 1:
                index = k - 1 if not passed else len(members) - 1
                return self._culprit(repo, parent, index, failed if not passed else state.tests,
                                     state, now, len(state.reruns) + k)
            state.step += 1
        state.started, state.probe_sha = False, None
        self.state.save(state)
        return StepResult("wait", parent.id, _runs(state))

    def _build_probe(self, parent: Batch, state: BisectState) -> None:
        """Save the new build_try first, so a crash resumes under a new branch name."""
        state.build_try += 1
        state.probe_sha = None
        self.state.save(state)
        pid = probe_id(parent.id, state.step, state.build_try)
        tree = self.git.open_tree(pid, parent.base_sha)
        try:
            for member in parent.members[:state.step]:
                if not self.git.merge(tree, member["head_sha"]):
                    raise _Abort(f"merge conflict building probe {state.step}")
            sha = self.git.tree_head(tree)
            self.git.push_batch(tree, pid)
        finally:
            self.git.close_tree(tree)
        state.probe_sha = sha
        self.state.save(state)

    def _culprit(self, repo: str, parent: Batch, index: int, failed: Sequence[str],
                 state: BisectState, now: datetime, runs: int) -> StepResult:
        return self._finish(repo, parent, state, "culprit",
                            lambda q, b: apply_culprit(q, b, index, failed, now), runs)

    def _abort(self, repo: str, parent: Batch, state: BisectState, now: datetime,
               cause: Exception) -> StepResult:
        why, charge = str(cause) or "git error", getattr(cause, "charge", True)
        trip = self.waits.breaker and getattr(cause, "fault", False)

        def apply(queue: Queue, batch: Batch) -> None:
            # A runner fault charges nobody now: the canary decides (outage.canary_passed).
            apply_abort(queue, batch, now, why, charge and not trip)
            if trip:
                outage.trip(queue, now, why, batch.members, "bisect")

        return self._finish(repo, parent, state, "aborted", apply, _runs(state))

    def _finish(self, repo: str, parent: Batch, state: BisectState, kind: str,
                apply: Callable[[Queue, Batch], None], runs: int) -> StepResult:
        with self.store.transaction(repo) as queue:
            live = bt.find_batch(queue, parent.id)
            if live is None or live.state != "bisecting":
                return StepResult("idle")
            if bt.has_moved_member(queue, live):  # pushed during this step
                apply_abort(queue, live, self.clock(), "head changed", False)
                kind = "aborted"
            else:
                apply(queue, live)
        self.state.delete(parent.id)
        return StepResult(kind, parent.id, runs)


def _tests(parent: Batch, members: List[Entry]) -> List[str]:
    head = len(f"failing {parent.id} {'0' * 40} {'0' * 32} ")
    return fit_tests(members[0].failed_tests if members else [], head)


def _runs(state: BisectState) -> int:
    done = state.step - 1 if state.phase == "prefix" else 0
    return len(state.reruns) + done


def _run_of(parent: Batch, state: BisectState) -> _Run:
    if state.phase == "rerun":
        return _Run(parent.id, parent.staging_sha, derive(parent.nonce, f"rerun{state.step}"))
    label = f"p{state.step}t{state.build_try}"
    return _Run(probe_id(parent.id, state.step, state.build_try), state.probe_sha or "",
                derive(parent.nonce, label))
