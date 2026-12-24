"""Fakes for the dispatcher tests: RunEnv recorder, forge, staging git, Pro port, config."""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from claudekit.queue.dispatch import Deps, Dispatcher
from claudekit.queue.dispatch_config import DispatchConfig, RepoCfg
from claudekit.queue.dispatch_ports import DiffInfo, ForgeError, PrFacts
from claudekit.queue.inbox import Inbox
from claudekit.queue.runner_git import ExecResult
from tests.queue_flow.helpers.fakes import FixedClock, seed_queue, seq_uuid  # noqa: F401

Call = Tuple[List[str], Optional[Path], float, Optional[Dict[str, str]], Optional[str]]


class FakeRunEnv:
    """Records every call; answers by the first matching ``(substring of joined argv, result)``."""

    def __init__(self) -> None:
        self.calls: List[Call] = []
        self._rules: List[Tuple[str, Any]] = []

    def on(self, needle: str, stdout: str = "", code: int = 0, stderr: str = "") -> "FakeRunEnv":
        self._rules.append((needle, ExecResult(code, stdout, stderr)))
        return self

    def __call__(self, argv: Sequence[str], cwd: Optional[Path], timeout: float,
                 env: Any, stdin: Optional[str]) -> ExecResult:
        self.calls.append((list(argv), cwd, timeout, dict(env) if env else None, stdin))
        joined = " ".join(argv)
        for needle, result in self._rules:
            if needle in joined:
                return result  # type: ignore[no-any-return]
        return ExecResult(0, "", "")

    def argvs(self) -> List[List[str]]:
        return [c[0] for c in self.calls]


def make_cfg(tmp_path: Path, **kw: Any) -> DispatchConfig:
    fields: Dict[str, Any] = dict(owner_login="owner", state_dir=tmp_path / "state",
                                  bot_login="bot")
    fields.update(kw)
    return DispatchConfig(**fields)


def facts(**kw: Any) -> PrFacts:
    fields: Dict[str, Any] = dict(state="open", draft=False, fork=False, author="owner",
                                  head_sha="a" * 40, base="main", labels=())
    fields.update(kw)
    return PrFacts(**fields)


class FakeForge:
    def __init__(self, by_pr: Optional[Dict[int, PrFacts]] = None,
                 actors: Optional[Dict[str, str]] = None) -> None:
        self.by_pr = by_pr or {}
        self.actors = actors or {}
        self.fail = False

    def facts(self, slug: str, prs: Sequence[int]) -> Dict[int, PrFacts]:
        if self.fail:
            raise ForgeError("pr_list_truncated")
        return {pr: self.by_pr[pr] for pr in prs if pr in self.by_pr}

    def label_actor(self, slug: str, pr: int, label: str) -> Optional[str]:
        return self.actors.get(label)


class FakeStagingGit:
    """Records calls; ``heads`` maps pr -> fetched sha, ``conflict_shas`` fail to merge."""

    def __init__(self, diffs: Optional[Dict[str, DiffInfo]] = None,
                 heads: Optional[Dict[int, str]] = None) -> None:
        self.diffs = diffs or {}
        self.heads = heads or {}
        self.conflict_shas: set = set()
        self.calls: List[str] = []
        self.on_call: Optional[Any] = None
        self.merge_results: Dict[str, Optional[bool]] = {}  # head sha -> probe answer
        self.merge_checks: List[Tuple[str, str]] = []

    def merge_check(self, base: str, head: str) -> Optional[bool]:
        self.merge_checks.append((base, head))
        return self.merge_results.get(head, True)

    def _rec(self, name: str) -> None:
        self.calls.append(name)
        if self.on_call:
            self.on_call(name)

    def fetch_trunk(self, trunk: str) -> str:
        self._rec("fetch_trunk")
        return "c" * 40

    def fetch_pr(self, pr: int) -> str:
        self._rec(f"fetch_pr {pr}")
        return self.heads.get(pr, "a" * 40)

    def diff(self, base: str, head: str) -> DiffInfo:
        self._rec("diff")
        return self.diffs.get(head, DiffInfo())

    def open_tree(self, batch_id: str, base: str) -> Path:
        self._rec("open_tree")
        return Path("/nonexistent") / batch_id

    def merge(self, tree: Path, sha: str) -> bool:
        self._rec("merge")
        return sha not in self.conflict_shas

    def tree_head(self, tree: Path) -> str:
        return "d" * 40

    def push_batch(self, tree: Path, batch_id: str) -> None:
        self._rec("push_batch")

    def close_tree(self, tree: Path) -> None:
        self._rec("close_tree")


class FakeProPort:
    def __init__(self, replies: Optional[Dict[str, Dict[str, Any]]] = None) -> None:
        self.replies = replies or {}
        self.calls: List[Tuple[str, Tuple[Any, ...]]] = []

    def _answer(self, verb: str, args: Tuple[Any, ...]) -> Dict[str, Any]:
        self.calls.append((verb, args))
        reply = self.replies.get(verb, {"ok": True, "verb": verb, "kind": "ok"})
        return reply(*args) if callable(reply) else reply

    def start(self, batch_id: str, sha: str, nonce: str) -> Dict[str, Any]:
        return self._answer("start", (batch_id, sha, nonce))

    def status(self, batch_id: str, nonce: Optional[str] = None) -> Dict[str, Any]:
        return self._answer("status", (batch_id, nonce))

    def cancel(self, batch_id: str) -> Dict[str, Any]:
        return self._answer("cancel", (batch_id,))

    def failing(self, batch_id: str, sha: str, nonce: str, tests: Sequence[str]) -> Dict[str, Any]:
        return self._answer("failing", (batch_id, sha, nonce, list(tests)))


class Rig:
    """A Dispatcher over a seeded queue file with every port faked (fake clock, no I/O)."""

    def __init__(self, tmp_path: Path, entries: Sequence[Any] = (), **cfg: Any) -> None:
        self.clock = FixedClock()
        repos = {"demo": RepoCfg("o/demo", tmp_path / "clone")}
        self.cfg = make_cfg(tmp_path, repos=repos, **cfg)
        self.store = seed_queue(self.cfg.state_dir, "demo", entries, self.clock)
        self.forge = FakeForge({e.pr: facts(head_sha=e.head_sha) for e in entries})
        self.git, self.pro = FakeStagingGit(), FakeProPort()
        counter = iter(range(1, 10_000))

        def uuid() -> str:
            return f"{next(counter):x}".ljust(32, "0")

        self.inbox = Inbox(tmp_path / "inbox", self.clock, uuid)
        self.sink: List[str] = []
        self.disp = Dispatcher(Deps(
            self.cfg, self.store, self.inbox, self.forge, lambda repo: self.git, self.pro,
            self.clock, uuid, render_board=lambda: self.sink.append("board")))

    def tick(self, advance_s: int = 0) -> Any:
        self.clock.moment += timedelta(seconds=advance_s)
        return self.disp.tick("demo")

    def queue(self) -> Any:
        return self.store.load("demo")

    def pause(self) -> None:
        with self.store.transaction("demo") as queue:
            queue.paused = True

