"""Fakes for the oracle tests: git, CI, reaper git and a Pro port that refuses reused ids."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Set, Tuple

from claudekit.queue.dispatch_ports import ForgeError
from claudekit.queue.forge_ci import CiFacts
from claudekit.queue.staging_git import StagingGitError
from tests.queue_flow.helpers.dispatch_fakes import FakeProPort


class FakeOracleGit:
    """Records calls; ``missing`` shas fail ``has_commit``; ``push_error`` makes pushes fail."""

    def __init__(self) -> None:
        self.calls: List[Tuple[str, ...]] = []
        self.missing: Set[str] = set()
        self.push_error: Optional[str] = None

    def has_commit(self, sha: str) -> bool:
        self.calls.append(("has_commit", sha))
        return sha not in self.missing

    def pin(self, parent_id: str, sha: str) -> None:
        self.calls.append(("pin", parent_id, sha))

    def unpin(self, parent_id: str) -> None:
        self.calls.append(("unpin", parent_id))

    def push_sha(self, sha: str, run_id: str) -> None:
        self.calls.append(("push_sha", sha, run_id))
        if self.push_error:
            raise StagingGitError(self.push_error)

    def names(self) -> List[str]:
        return [c[0] for c in self.calls]


class FakeCi:
    """``by_sha`` maps a head sha to ``CiFacts`` or an exception to raise (e.g. ``ForgeError``)."""

    def __init__(self, default: Optional[CiFacts] = None) -> None:
        self.default = default or CiFacts("ok")
        self.by_sha: Dict[str, Any] = {}
        self.calls: List[Tuple[str, str]] = []

    def member_ci(self, slug: str, sha: str) -> CiFacts:
        self.calls.append((slug, sha))
        value = self.by_sha.get(sha, self.default)
        if isinstance(value, Exception):
            raise value
        return value  # type: ignore[no-any-return]


class FakeReaperGit:
    """``tips`` maps a remote branch to its sha; deletions are recorded and applied."""

    def __init__(self, tips: Optional[Dict[str, str]] = None) -> None:
        self.tips: Dict[str, str] = dict(tips or {})
        self.deleted: List[str] = []

    def remote_tip(self, branch: str) -> Optional[str]:
        return self.tips.get(branch)

    def delete_remote(self, branch: str) -> None:
        self.deleted.append(branch)
        self.tips.pop(branch, None)


class StrictProPort:
    """Wraps ``FakeProPort``; a start on an id whose run already left a result is refused.

    ``finish`` marks a result; ``start_errors`` are consumed before normal answers; ``busy``
    (a holder batch id) makes every start answer busy. Statuses come from ``set_status``.
    """

    def __init__(self, inner: Optional[FakeProPort] = None) -> None:
        self.inner = inner or FakeProPort()
        self.running: Set[str] = set()
        self.finished: Set[str] = set()
        self.start_errors: List[Dict[str, Any]] = []
        self.busy: Optional[Dict[str, Any]] = None
        self.statuses: Dict[str, Dict[str, Any]] = {}
        self.started: List[str] = []

    def start(self, batch_id: str, sha: str, nonce: str) -> Dict[str, Any]:
        self.inner.start(batch_id, sha, nonce)
        if self.start_errors:
            return self.start_errors.pop(0)
        if batch_id in self.finished:
            return {"ok": False, "kind": "error", "error": "already_run"}
        if self.busy is not None:
            return {"ok": False, "kind": "busy", "error": "busy", "holder": self.busy}
        again = batch_id in self.running
        self.running.add(batch_id)
        self.started.append(batch_id)
        reply: Dict[str, Any] = {"ok": True, "kind": "ok", "verb": "start"}
        if again:
            reply["already"] = True
        return reply

    def finish(self, batch_id: str, nonce: str, sha: str, exit_code: int = 0,
               **flags: Any) -> None:
        self.running.discard(batch_id)
        self.finished.add(batch_id)
        result = {"exit": exit_code, "duration_s": 60, **flags}
        self.statuses[batch_id] = {"kind": "ok", "suite": {
            "nonce": nonce, "sha": sha, "state": "done", "result": result}}

    def set_status(self, batch_id: str, reply: Dict[str, Any]) -> None:
        self.statuses[batch_id] = reply

    def status(self, batch_id: str, nonce: Optional[str] = None) -> Dict[str, Any]:
        self.inner.status(batch_id, nonce)
        return self.statuses.get(batch_id, {"kind": "ok", "suite": None})

    def cancel(self, batch_id: str) -> Dict[str, Any]:
        return self.inner.cancel(batch_id)

    def failing(self, batch_id: str, sha: str, nonce: str, tests: Any) -> Dict[str, Any]:
        return self.inner.failing(batch_id, sha, nonce, tests)


def forbidden() -> ForgeError:
    return ForgeError("ci_forbidden")
