"""Git wrapper for the Pro runner: argv lists only, validated values only, injected exec."""
from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional, Sequence

from claudekit.queue import runner_args
from claudekit.queue.checks import clean_text
from claudekit.queue.runner_config import RunnerConfig

QUICK_S = 30.0
OUT_CAP = 64 * 1024


@dataclass(frozen=True)
class ExecResult:
    returncode: int
    stdout: str = ""
    stderr: str = ""


Exec = Callable[[Sequence[str], Optional[Path], float], ExecResult]


class GitError(Exception):
    def __init__(self, kind: str, detail: str = "") -> None:
        super().__init__(kind)
        self.kind = kind  # fetch_failed | worktree_failed
        self.detail = clean_text(detail, 300)


class Git:
    def __init__(self, run: Exec, cfg: RunnerConfig) -> None:
        self.run, self.cfg = run, cfg
        self._reap_re = re.compile(re.escape(cfg.worktree_prefix) + r"b-[0-9]{8}-[0-9a-f]{6}")

    def _git(self, args: Sequence[str], timeout: float, kind: str, cwd: Optional[Path] = None) -> str:
        argv: List[str] = ["git", "-C", str(self.cfg.repo_dir)]
        if cwd is not None:
            argv += ["-C", str(cwd)]
        argv += list(args)
        result = self.run(argv, None, timeout)
        if result.returncode != 0:
            raise GitError(kind, result.stderr)
        return result.stdout

    def fetch_batch(self, batch_id: str) -> str:
        if not runner_args.is_batch_id(batch_id):
            raise GitError("fetch_failed", "bad batch id")
        ref = f"refs/heads/queue/batch-{batch_id}"
        self._git(["fetch", "--no-tags", "--quiet", "--", self.cfg.remote, ref],
                  self.cfg.fetch_timeout_s, "fetch_failed")
        out = self._git(["rev-parse", "--verify", "FETCH_HEAD^{commit}"], QUICK_S, "fetch_failed")
        sha = out.strip()
        if not runner_args.is_sha(sha):
            raise GitError("fetch_failed", "fetched ref is not a commit")
        return sha

    def _owned(self, path: Path) -> Path:
        ok = (path.parent == self.cfg.worktree_parent
              and self._reap_re.fullmatch(path.name) is not None)
        if not ok:
            raise GitError("worktree_failed", "path outside the runner worktree area")
        return path

    def head_sha(self, path: Path) -> Optional[str]:
        try:
            out = self._git(["rev-parse", "--verify", "HEAD^{commit}"], QUICK_S,
                            "worktree_failed", cwd=self._owned(path))
        except GitError:
            return None
        sha = out.strip()
        return sha if runner_args.is_sha(sha) else None

    def scrub_worktree(self, path: Path) -> None:
        tree = self._owned(path)
        self._git(["reset", "--hard", "--quiet"], self.cfg.worktree_timeout_s, "worktree_failed", tree)
        self._git(["clean", "-fdx"], self.cfg.worktree_timeout_s, "worktree_failed", tree)

    def add_worktree(self, path: Path, sha: str) -> None:
        if not runner_args.is_sha(sha):
            raise GitError("worktree_failed", "bad sha")
        self._git(["worktree", "add", "--detach", str(self._owned(path)), sha],
                  self.cfg.worktree_timeout_s, "worktree_failed")

    def remove_worktree(self, path: Path) -> None:
        tree = self._owned(path)
        if not tree.exists() and not tree.is_symlink():
            return
        try:
            self._git(["worktree", "remove", "--force", str(tree)],
                      self.cfg.worktree_timeout_s, "worktree_failed")
        except GitError:
            shutil.rmtree(tree, ignore_errors=True)

    def prune(self) -> None:
        self._git(["worktree", "prune"], QUICK_S, "worktree_failed")

    def reap(self, keep_id: str, now_ts: float) -> int:
        """Remove foreign batch worktrees older than ``reap_after_s``; returns the count."""
        parent, removed = self.cfg.worktree_parent, 0
        try:
            names = sorted(p for p in parent.iterdir() if self._reap_re.fullmatch(p.name))
        except OSError:
            return 0
        for path in names:
            if path.name.endswith(keep_id):
                continue
            try:
                old = now_ts - path.stat().st_mtime > self.cfg.reap_after_s
            except OSError:
                continue
            if old:
                self.remove_worktree(path)
                removed += 1
        if removed:
            self.prune()
        return removed
