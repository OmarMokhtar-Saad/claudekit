"""Landing git port: fetch the tested branch, check ancestry, push one sha to main.

The push argv is bare; credentials reach git through the environment only. ``PUSH_AUTH`` picks the
env builder (the INSTALL smoke test chooses it): ``helper`` (gh credential helper) or ``extraheader``.
"""
from __future__ import annotations

import base64
from pathlib import Path
from typing import Dict, Mapping, Optional, Sequence

from claudekit.queue import runner_args
from claudekit.queue.dispatch_ports import RunEnv, scrub_env
from claudekit.queue.runner_git import ExecResult
from claudekit.queue.staging_git import _AUTH, TIMEOUT_S, StagingGitError

PUSH_AUTH = "helper"
_NO_REF = "couldn't find remote ref"


def push_env(token: str, mode: str) -> Dict[str, str]:
    """Environment for the push; the token never enters argv."""
    if mode == "helper":
        env = scrub_env(token)
        env.update({
            "GIT_CONFIG_COUNT": "2",
            "GIT_CONFIG_KEY_0": "credential.helper", "GIT_CONFIG_VALUE_0": "",
            "GIT_CONFIG_KEY_1": "credential.helper",
            "GIT_CONFIG_VALUE_1": "!gh auth git-credential",
        })
        return env
    if mode == "extraheader":
        raw = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        env = scrub_env(None)
        env.update({
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader",
            "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {raw}",
        })
        return env
    raise ValueError("bad_push_auth")


class LandGit:
    def __init__(self, clone: Path, run: RunEnv, env_read: Mapping[str, str],
                 remote: str = "origin", auth: Optional[str] = None) -> None:
        self.clone = clone
        self._run = run
        self._env = env_read
        self._remote = remote
        self._auth = auth

    def _exec(self, args: Sequence[str], env: Optional[Mapping[str, str]] = None) -> ExecResult:
        return self._run(["git", *args], self.clone, TIMEOUT_S, env or self._env, None)

    def _ok(self, args: Sequence[str], kind: str) -> str:
        res = self._exec(args)
        if res.returncode != 0:
            raise StagingGitError(kind)
        return res.stdout

    def _fetch(self, ref: str) -> Optional[str]:
        res = self._exec([*_AUTH, "fetch", "--no-tags", "--quiet", "--", self._remote, ref])
        if res.returncode != 0:
            if _NO_REF in res.stderr:
                return None
            raise StagingGitError("fetch")
        sha = self._ok(["rev-parse", "--verify", "FETCH_HEAD^{commit}"], "fetch").strip()
        if not runner_args.is_sha(sha):
            raise StagingGitError("fetch")
        return sha

    def fetch_trunk(self, trunk: str) -> str:
        if not trunk or trunk.startswith("-") or ".." in trunk or " " in trunk:
            raise StagingGitError("bad_trunk")
        sha = self._fetch(f"refs/heads/{trunk}")
        if sha is None:
            raise StagingGitError("fetch")
        return sha

    def fetch_branch(self, batch_id: str) -> Optional[str]:
        """Tip of ``queue/batch-<id>``, or None when the remote branch does not exist."""
        if not runner_args.is_batch_id(batch_id):
            raise StagingGitError("bad_batch_id")
        return self._fetch(f"refs/heads/queue/batch-{batch_id}")

    def has_commit(self, sha: str) -> bool:
        if not runner_args.is_sha(sha):
            raise StagingGitError("bad_sha")
        return self._exec(["cat-file", "-e", f"{sha}^{{commit}}"]).returncode == 0

    def is_ancestor(self, base: str, sha: str) -> bool:
        if not (runner_args.is_sha(base) and runner_args.is_sha(sha)):
            raise StagingGitError("bad_sha")
        return self._exec(["merge-base", "--is-ancestor", base, sha]).returncode == 0

    def push_main(self, sha: str, token: str) -> ExecResult:
        if not runner_args.is_sha(sha):
            raise StagingGitError("bad_sha")
        return self._exec(["push", "origin", f"{sha}:refs/heads/main"],
                          push_env(token, self._auth or PUSH_AUTH))
