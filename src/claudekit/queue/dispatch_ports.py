"""Ports of the dispatcher: every process or network effect goes through one of these."""
from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import (
    TYPE_CHECKING,
    Any,
    Callable,
    Dict,
    List,
    Mapping,
    Optional,
    Protocol,
    Sequence,
    Tuple,
)

from claudekit.queue.runner_git import ExecResult

if TYPE_CHECKING:
    from claudekit.queue.forge_ci import CiFacts

# argv list (never a shell), cwd, timeout seconds, env, stdin text.
RunEnv = Callable[
    [Sequence[str], Optional[Path], float, Optional[Mapping[str, str]], Optional[str]], ExecResult
]


def scrub_env(token: Optional[str] = None, environ: Optional[Mapping[str, str]] = None) -> Dict[str, str]:
    """The only environment a subprocess gets: PATH, HOME, LANG, never prompts, token if any."""
    source = os.environ if environ is None else environ
    env = {k: source[k] for k in ("PATH", "HOME", "LANG") if k in source}
    env["GIT_TERMINAL_PROMPT"] = "0"
    if token:
        env["GH_TOKEN"] = token
    return env


def subprocess_run(argv: Sequence[str], cwd: Optional[Path], timeout: float,
                   env: Optional[Mapping[str, str]], stdin: Optional[str]) -> ExecResult:
    """Real ``RunEnv``: argv list, no shell, bounded time; a missing binary or timeout is rc 255."""
    try:
        done = subprocess.run(list(argv), cwd=cwd, env=None if env is None else dict(env),
                              input=stdin, capture_output=True, text=True, errors="replace",
                              timeout=timeout, shell=False, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return ExecResult(255, "", type(exc).__name__)
    return ExecResult(done.returncode, done.stdout, done.stderr)


class ForgeError(Exception):
    """The forge answer cannot be trusted; ``reason`` is a fixed code."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class PrFacts:
    state: str  # open | closed | merged
    draft: bool
    fork: bool
    author: str
    head_sha: str
    base: str
    labels: Tuple[str, ...] = ()


@dataclass(frozen=True)
class DiffInfo:
    """``paths`` holds every path touched, both sides of a rename."""

    paths: Tuple[str, ...] = ()
    files: int = 0
    lines: int = 0
    binary_files: int = 0
    text: str = ""


@dataclass(frozen=True)
class StagingResult:
    staging_sha: str
    merged: List[int] = field(default_factory=list)
    conflicts: List[int] = field(default_factory=list)
    moved: List[int] = field(default_factory=list)


class Forge(Protocol):
    def facts(self, slug: str, prs: Sequence[int]) -> Dict[int, PrFacts]: ...

    def label_actor(self, slug: str, pr: int, label: str) -> Optional[str]: ...


class StagingGit(Protocol):
    def fetch_trunk(self, trunk: str) -> str: ...

    def fetch_pr(self, pr: int) -> str:
        """Fetch ``pull/<pr>/head`` and return the fetched sha."""

    def diff(self, base: str, head: str) -> DiffInfo: ...

    def merge_check(self, base: str, head: str) -> Optional[bool]:
        """Test-merge: True clean, False proven conflict, None unknown. Never raises."""

    def open_tree(self, batch_id: str, base: str) -> Path: ...

    def merge(self, tree: Path, sha: str) -> bool:
        """``--no-ff`` merge; False after a conflict (already aborted)."""

    def tree_head(self, tree: Path) -> str: ...

    def push_batch(self, tree: Path, batch_id: str) -> None: ...

    def close_tree(self, tree: Path) -> None: ...


class ProPort(Protocol):
    def start(self, batch_id: str, sha: str, nonce: str) -> Dict[str, Any]: ...

    def status(self, batch_id: str, nonce: Optional[str] = None) -> Dict[str, Any]: ...

    def cancel(self, batch_id: str) -> Dict[str, Any]: ...

    def failing(self, batch_id: str, sha: str, nonce: str, tests: Sequence[str]) -> Dict[str, Any]: ...


class CiPort(Protocol):
    def member_ci(self, slug: str, sha: str) -> "CiFacts": ...


class OraclePort(Protocol):
    def holds_runner(self, repo: str) -> bool: ...

    def step(self, repo: str, repo_cfg: Any, report: Any, allow_start: bool = True) -> None: ...
