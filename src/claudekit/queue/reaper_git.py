"""Real ``ReaperGit``: git over argv lists on the dispatcher clone. No shell, no force flags."""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Mapping, Optional

from claudekit.queue.dispatch_ports import RunEnv

TIMEOUT_S = 120.0
# Duplicate of staging_git._AUTH (private there).
_AUTH = ["-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential"]
_HEADS = "refs/heads/"


class GitReaper:
    def __init__(self, clone: Path, run: RunEnv, env: Mapping[str, str], remote: str = "origin"):
        self.clone = clone
        self._run = run
        self._env = env
        self._remote = remote

    def _git(self, args: List[str]) -> str:
        res = self._run(["git", *args], self.clone, TIMEOUT_S, self._env, None)
        if res.returncode != 0:
            raise RuntimeError(f"git {args[0]} failed")
        return res.stdout

    def local_branches(self) -> Dict[str, str]:
        out = self._git(["for-each-ref", "--format=%(refname:short) %(objectname)",
                         "refs/heads/queue/"])
        pairs = (line.split(" ") for line in out.splitlines() if " " in line)
        return {p[0]: p[1] for p in pairs}

    def worktrees(self) -> Dict[Path, str]:
        found: Dict[Path, str] = {}
        current: Optional[Path] = None
        for line in self._git(["worktree", "list", "--porcelain"]).splitlines():
            if line.startswith("worktree "):
                current = Path(line[len("worktree "):])
            elif line.startswith("branch ") and current is not None:
                ref = line[len("branch "):]
                found[current] = ref[len(_HEADS):] if ref.startswith(_HEADS) else ref
        return found

    def remove_worktree(self, path: Path) -> None:
        self._git(["worktree", "remove", "--force", str(path)])
        self._git(["worktree", "prune"])

    def remote_tip(self, branch: str) -> Optional[str]:
        out = self._git([*_AUTH, "ls-remote", "--heads", self._remote, f"{_HEADS}{branch}"])
        for line in out.splitlines():
            sha, _, ref = line.partition("\t")
            if ref == f"{_HEADS}{branch}":
                return sha
        return None

    def delete_remote(self, branch: str) -> None:
        self._git([*_AUTH, "push", "--quiet", "--delete", self._remote, f"{_HEADS}{branch}"])

    def delete_local(self, branch: str) -> None:
        self._git(["branch", "-D", branch])
