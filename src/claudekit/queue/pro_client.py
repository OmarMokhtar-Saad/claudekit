"""Dispatcher side of the Pro runner channel: ssh forced command, validated tokens only."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence

from claudekit.queue import runner_args
from claudekit.queue.dispatch_config import HOST_RE
from claudekit.queue.dispatch_ports import RunEnv

REPLY_CAP = 64 * 1024
SSH_TIMEOUT_S = 60.0
BUSY_CODE = 3
SSH_FAILED = 255


class ProUnreachable(Exception):
    """No trustworthy answer: ssh failed, or the reply is not one bounded JSON object."""


class ProClient:
    def __init__(self, run: RunEnv, host: str, key: Path, env: Mapping[str, str],
                 user: Optional[str] = None) -> None:
        if not HOST_RE.match(host) or (user is not None and not HOST_RE.match(user)):
            raise ValueError("bad host or user")
        if not Path(key).is_absolute():
            raise ValueError("key must be absolute")
        self._run = run
        self._key = str(key)
        self._env = env
        self._target = host if user is None else f"{user}@{host}"

    def _argv(self, remote: str) -> List[str]:
        return ["ssh", "-i", self._key, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
                "-o", "ConnectTimeout=10", "-o", "IdentitiesOnly=yes", self._target, remote]

    def _call(self, remote: str) -> Dict[str, Any]:
        res = self._run(self._argv(remote), None, SSH_TIMEOUT_S, self._env, None)
        if res.returncode == SSH_FAILED or len(res.stdout) > REPLY_CAP:
            raise ProUnreachable("ssh_failed" if res.returncode == SSH_FAILED else "reply_too_big")
        try:
            body = json.loads(res.stdout)
        except ValueError as exc:
            raise ProUnreachable("bad_reply") from exc
        if not isinstance(body, dict) or not isinstance(body.get("ok"), bool):
            raise ProUnreachable("bad_reply")
        if res.returncode == BUSY_CODE:
            return {**body, "kind": "busy"}
        return {**body, "kind": "ok" if body["ok"] and res.returncode == 0 else "error"}

    def start(self, batch_id: str, sha: str, nonce: str) -> Dict[str, Any]:
        if not (runner_args.is_batch_id(batch_id) and runner_args.is_sha(sha)
                and runner_args.is_nonce(nonce)):
            raise ValueError("bad start tokens")
        return self._call(f"start {batch_id} {sha} {nonce}")

    def status(self, batch_id: str, nonce: Optional[str] = None) -> Dict[str, Any]:
        """With ``nonce``, a suite reply carrying another nonce is reported ``mismatch``."""
        if not runner_args.is_batch_id(batch_id) or (nonce is not None and not runner_args.is_nonce(nonce)):
            raise ValueError("bad status tokens")
        reply = self._call(f"status {batch_id}")
        suite = reply.get("suite")
        if nonce is not None and isinstance(suite, dict) and suite.get("nonce") != nonce:
            return {**reply, "kind": "mismatch"}
        return reply

    def cancel(self, batch_id: str) -> Dict[str, Any]:
        if not runner_args.is_batch_id(batch_id):
            raise ValueError("bad batch id")
        return self._call(f"cancel {batch_id}")

    def failing(self, batch_id: str, sha: str, nonce: str, tests: Sequence[str]) -> Dict[str, Any]:
        if not (runner_args.is_batch_id(batch_id) and runner_args.is_sha(sha)
                and runner_args.is_nonce(nonce) and all(runner_args.is_test_id(t) for t in tests)):
            raise ValueError("bad failing tokens")
        remote = " ".join(["failing", batch_id, sha, nonce, *tests])
        if len(remote) > runner_args.MAX_RAW:
            raise ValueError("failing command too long")
        return self._call(remote)
