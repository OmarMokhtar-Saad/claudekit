"""Fakes for the dispatcher tests: RunEnv recorder, forge, staging git, Pro port, config."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from claudekit.queue.dispatch_config import DispatchConfig
from claudekit.queue.dispatch_ports import DiffInfo, ForgeError, PrFacts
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
    def __init__(self, diffs: Optional[Dict[str, DiffInfo]] = None) -> None:
        self.diffs = diffs or {}
        self.calls: List[str] = []

    def fetch_trunk(self, trunk: str) -> str:
        self.calls.append("fetch_trunk")
        return "c" * 40

    def fetch_pr(self, pr: int) -> str:
        self.calls.append(f"fetch_pr {pr}")
        return "a" * 40

    def diff(self, base: str, head: str) -> DiffInfo:
        return self.diffs.get(head, DiffInfo())


class FakeProPort:
    def __init__(self, replies: Optional[Dict[str, Dict[str, Any]]] = None) -> None:
        self.replies = replies or {}
        self.calls: List[Tuple[str, Tuple[Any, ...]]] = []

    def _answer(self, verb: str, args: Tuple[Any, ...]) -> Dict[str, Any]:
        self.calls.append((verb, args))
        return self.replies.get(verb, {"ok": True, "verb": verb})

    def start(self, batch_id: str, sha: str, nonce: str) -> Dict[str, Any]:
        return self._answer("start", (batch_id, sha, nonce))

    def status(self, batch_id: str, nonce: Optional[str] = None) -> Dict[str, Any]:
        return self._answer("status", (batch_id, nonce))

    def cancel(self, batch_id: str) -> Dict[str, Any]:
        return self._answer("cancel", (batch_id,))

