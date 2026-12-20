"""``ck ship``, ``ck receipt``, ``ck queue enqueue``: the only place with real processes and clocks."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Sequence

from claudekit.queue import config, receipt
from claudekit.queue import ship as shipper
from claudekit.queue.inbox import MAX_BYTES, Inbox
from claudekit.queue.runner_git import ExecResult
from claudekit.queue.ship_vcs import Vcs, VcsError
from claudekit.queue.transport import TransportError, validate_enqueue

OUT_CAP = 64 * 1024
DEFAULT_TEST_TIMEOUT = 1800.0


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _text(raw: object) -> str:
    data = raw if isinstance(raw, bytes) else str(raw or "").encode("utf-8", "replace")
    return data[:OUT_CAP].decode("utf-8", errors="replace")


def real_run(argv: Sequence[str], cwd: Optional[Path], timeout: float,
             stdin: Optional[bytes]) -> ExecResult:
    """Run one argv without a shell. The full environment is passed on purpose (ssh agent, gh)."""
    try:
        done = subprocess.run(list(argv), cwd=cwd, input=stdin, capture_output=True, shell=False,
                              timeout=timeout, env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
    except subprocess.TimeoutExpired:
        return ExecResult(124, "", "timeout")
    except OSError as exc:
        return ExecResult(127, "", str(exc))
    return ExecResult(done.returncode, _text(done.stdout), _text(done.stderr))


def _config(args) -> config.Config:
    return config.load(Path(args.config) if getattr(args, "config", None) else None)


def run_receipt_cmd(args) -> int:
    vcs = Vcs(real_run, Path.cwd())
    try:
        if args.check:
            head = vcs.head_sha()
            common = vcs.common_dir()
            verdict = receipt.judge(receipt.load(common, head), head,
                                    receipt.newest_other(common, head))
            print(verdict.reason)
            return 0 if verdict.ok else 1
        rec = receipt.run_receipt(vcs, real_run, _now, args.scope, args.cmd or "", args.timeout)
    except (ValueError, VcsError) as exc:
        print(f"receipt: {exc}", file=sys.stderr)
        return 2
    print(f"receipt {rec.sha[:7]} scope={rec.scope} exit={rec.exit} tests={rec.tests_ran}")
    return 0 if rec.exit == 0 else 1


def run_ship(args) -> int:
    try:
        cfg = _config(args)
        deps = shipper.ShipDeps(run=real_run, clock=_now, rand=lambda: uuid.uuid4().hex[:6],
                                uuid_factory=uuid.uuid4, env=os.environ,
                                remote_ck=os.environ.get("CK_QUEUE_REMOTE_CK", "ck"))
        opts = shipper.ShipOptions(work_id=args.work_id, dry_run=args.dry_run)
        result = shipper.ship(Vcs(real_run, Path.cwd()), cfg, deps, opts)
    except (shipper.ShipRefused, config.ConfigError, TransportError) as exc:
        print(f"ship: {exc}", file=sys.stderr)
        return 2
    for step in result.steps:
        print(step)
    if result.note:
        print(result.note)
    return 0


def _fail(message: str) -> int:
    print(f"enqueue: {message}", file=sys.stderr)
    return 2


def run_enqueue(args) -> int:
    try:
        cfg = _config(args)
    except config.ConfigError as exc:
        return _fail(str(exc))
    if cfg.role == "pro":
        return _fail("run this on the dispatcher host (role pro has no inbox)")
    raw = sys.stdin.buffer.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        return _fail(f"payload too large (> {MAX_BYTES} bytes)")
    try:
        payload = json.loads(raw.decode("utf-8"))
        validate_enqueue(payload, cfg, _now())
        path = Inbox(cfg.inbox_dir, _now, uuid.uuid4).drop("enqueue", payload)
    except (ValueError, OSError) as exc:  # JSON and unicode errors are ValueErrors
        return _fail(str(exc))
    print(f"queued {path.name}")
    return 0
