"""Docs readers mode: a batch that changed only vetted doc files runs only the tests that read them.

Fail closed: every doubt (opt-in off, git error, odd status, empty or huge diff, a reader file
missing from the worktree) returns None, which means "run the full suite". Globs and the reader
list are vetted in code (runner_docs_readers); config can only switch the mode on, and
tests/queue_flow/test_docs_readers_guard.py fails if a test that reads those docs is not listed.
"""
from __future__ import annotations

import re
from typing import TYPE_CHECKING, Callable, List, Optional, Sequence, Tuple

from claudekit.queue import runner_args
from claudekit.queue.runner_docs_readers import READER_TESTS, VETTED_GLOBS

if TYPE_CHECKING:  # annotations only
    from pathlib import Path

    from claudekit.queue.runner_config import RunnerConfig
    from claudekit.queue.runner_git import Exec

MAX_FILES = 200
BASE_REF = "refs/ck-queue/docs-base"
_OK_STATUS = frozenset("AMD")
Note = Callable[[str], None]


def glob_regex(glob: str) -> "re.Pattern[str]":
    """``**/`` any dirs, ``**`` anything, ``*`` within one segment; all else literal."""
    out, i = "", 0
    while i < len(glob):
        if glob.startswith("**/", i):
            out, i = out + r"(?:.*/)?", i + 3
        elif glob.startswith("**", i):
            out, i = out + ".*", i + 2
        elif glob[i] == "*":
            out, i = out + "[^/]*", i + 1
        else:
            out, i = out + re.escape(glob[i]), i + 1
    return re.compile(out)


def parse_diff(raw: str) -> Optional[List[Tuple[str, str]]]:
    """``--name-status -z`` output as (status, path) pairs, or None when malformed."""
    parts = raw.split("\0")
    if parts and parts[-1] == "":
        parts.pop()
    if not parts or len(parts) % 2:
        return None
    pairs = [(parts[i], parts[i + 1]) for i in range(0, len(parts), 2)]
    return pairs


def _clean_path(path: str) -> bool:
    return bool(path) and not path.startswith("/") and ".." not in path.split("/")


class DocsOnly:
    def __init__(self, run: "Exec", cfg: "RunnerConfig", note: Note = lambda m: None) -> None:
        self.run, self.cfg, self.note = run, cfg, note
        self._res = [glob_regex(g) for g in VETTED_GLOBS] if cfg.docs_only_readers else []

    def matches(self, path: str) -> bool:
        return _clean_path(path) and any(r.fullmatch(path) for r in self._res)

    def _out(self, argv: Sequence[str], timeout: float) -> Optional[str]:
        res = self.run(["git", *argv], None, timeout)
        return res.stdout if res.returncode == 0 else None

    def _base(self, worktree: "Path", sha: str) -> Optional[str]:
        cfg, repo = self.cfg, ["-C", str(self.cfg.repo_dir)]
        refspec = f"+refs/heads/{cfg.docs_only_trunk}:{BASE_REF}"
        if self._out([*repo, "fetch", "--no-tags", "--quiet", "--", cfg.remote, refspec],
                     cfg.fetch_timeout_s) is None:
            return None
        trunk = (self._out([*repo, "rev-parse", "--verify", BASE_REF + "^{commit}"], 30) or "").strip()
        if not runner_args.is_sha(trunk):
            return None
        base = (self._out(["-C", str(worktree), "merge-base", trunk, sha], 30) or "").strip()
        return base if runner_args.is_sha(base) else None

    def _changed(self, raw: Optional[str]) -> Optional[List[str]]:
        pairs = parse_diff(raw) if raw is not None else None
        if not pairs or len(pairs) > MAX_FILES:
            return None
        if any(st not in _OK_STATUS or not self.matches(p) for st, p in pairs):
            return None
        return [p for _, p in pairs]

    def decide(self, worktree: "Path", sha: str) -> Optional[List[str]]:
        """The changed files when every one is vetted prose, else None (run the suite)."""
        if not self._res or not runner_args.is_sha(sha):
            return None
        try:
            base = self._base(worktree, sha)
            if base is None:
                return None
            raw = self._out(["-C", str(worktree), "diff", "--name-status", "-z",
                             "--no-renames", base, sha], 60)
            return self._changed(raw)
        except Exception as exc:  # any surprise means: run the suite
            self.note(f"docs_only_error {type(exc).__name__}")
            return None


def reader_targets(worktree: "Path") -> Optional[List[str]]:
    """The vetted reader files, or None when any is absent from the worktree (run everything)."""
    if all((worktree / t.split("::")[0]).is_file() for t in READER_TESTS):
        return list(READER_TESTS)
    return None
