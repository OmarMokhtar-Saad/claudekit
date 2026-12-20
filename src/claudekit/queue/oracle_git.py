"""Oracle git port: pin a staging sha, push it as a fresh run branch. Never ``--force``."""
from __future__ import annotations

from pathlib import Path
from typing import Mapping, Sequence

from claudekit.queue import runner_args
from claudekit.queue.dispatch_ports import RunEnv
from claudekit.queue.staging_git import _AUTH, TIMEOUT_S, StagingGitError

_PIN = "refs/queue/oracle/"


class OracleGit:
    def __init__(self, clone: Path, run: RunEnv, env: Mapping[str, str], remote: str = "origin"):
        self.clone = clone
        self._run = run
        self._env = env
        self._remote = remote

    def _git(self, args: Sequence[str], kind: str = "git_failed") -> str:
        res = self._run(["git", *args], self.clone, TIMEOUT_S, self._env, None)
        if res.returncode != 0:
            raise StagingGitError(kind)
        return res.stdout

    def has_commit(self, sha: str) -> bool:
        if not runner_args.is_sha(sha):
            return False
        res = self._run(["git", "cat-file", "-e", f"{sha}^{{commit}}"], self.clone, TIMEOUT_S,
                        self._env, None)
        return res.returncode == 0

    def pin(self, parent_id: str, sha: str) -> None:
        if not (runner_args.is_batch_id(parent_id) and runner_args.is_sha(sha)):
            raise StagingGitError("bad_id")
        self._git(["update-ref", f"{_PIN}{parent_id}", sha])

    def unpin(self, parent_id: str) -> None:
        if not runner_args.is_batch_id(parent_id):
            raise StagingGitError("bad_id")
        self._git(["update-ref", "-d", f"{_PIN}{parent_id}"])

    def push_sha(self, sha: str, run_id: str) -> None:
        if not (runner_args.is_sha(sha) and runner_args.is_batch_id(run_id)):
            raise StagingGitError("bad_id")
        self._git([*_AUTH, "push", "--quiet", self._remote,
                   f"{sha}:refs/heads/queue/batch-{run_id}"], kind="push")
