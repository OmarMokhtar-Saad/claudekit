"""``ck queue dry-run``: ask the dispatcher for a test-only run of one PR. Never reads state."""
from __future__ import annotations

import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from claudekit.cli.queue.ship import _config, real_run
from claudekit.queue import checks, config
from claudekit.queue.dry_run_store import Record, validate
from claudekit.queue.inbox import MAX_BYTES, Inbox
from claudekit.queue.ship_vcs import Vcs, VcsError
from claudekit.queue.transport import SshEnqueue, TransportError


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _checked(payload: object, cfg: config.Config) -> Record:
    """Only the wire fields of a request for a configured repo, or ValueError."""
    if not isinstance(payload, dict):
        raise ValueError("payload must be a JSON object")
    repo = payload.get("repo")
    if not checks.valid_repo(repo) or repo not in cfg.trunk:
        raise ValueError("repo: not a configured repo")
    return validate(payload)


def _from_flags(args, cfg: config.Config) -> Record:
    repo = args.repo
    if repo is None:
        if len(cfg.trunk) != 1:
            raise ValueError("name one with --repo: the config does not have exactly one repo")
        repo = next(iter(cfg.trunk))
    sha = args.sha if args.sha is not None else Vcs(real_run, Path.cwd()).head_sha()
    return _checked({"repo": repo, "pr": args.pr, "head_sha": sha}, cfg)


def _from_stdin(cfg: config.Config) -> Record:
    raw = sys.stdin.buffer.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError(f"payload too large (> {MAX_BYTES} bytes)")
    return _checked(json.loads(raw.decode("utf-8")), cfg)


def _send(args) -> str:
    if (args.pr is None) == (args.json is None):
        raise ValueError("give exactly one of a PR number or --json")
    if args.json is not None and (args.sha is not None or args.repo is not None):
        raise ValueError("--json takes no --sha or --repo: the payload carries both")
    cfg = _config(args)
    if cfg.role == "pro":
        if args.json is not None:
            raise ValueError("run --json on the dispatcher host (role pro has no inbox)")
        if not cfg.air_host:
            raise ValueError("air_host is not set in the queue config")
        remote_ck = os.environ.get("CK_QUEUE_REMOTE_CK", "ck")
        ssh = SshEnqueue(real_run, cfg.air_host, remote_ck, command="dry-run")
        return ssh.send(_from_flags(args, cfg))
    payload = _from_stdin(cfg) if args.json is not None else _from_flags(args, cfg)
    path = Inbox(cfg.inbox_dir, _now, uuid.uuid4).drop("dry-run", payload)
    return f"queued {path.name}"


def run(args) -> int:
    try:
        print(_send(args))
    except (ValueError, OSError, config.ConfigError, TransportError, VcsError) as exc:
        print(f"dry-run: {exc}", file=sys.stderr)
        return 2
    return 0
