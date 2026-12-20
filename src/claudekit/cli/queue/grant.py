"""The grant receiver: the Air end of the owner's typed /queue grant (JSON on stdin)."""
from __future__ import annotations

import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from claudekit.queue import checks, config, grant_send, transport
from claudekit.queue.inbox import MAX_BYTES, Inbox


def _fail(message: str) -> int:
    print(f"grant: {checks.clean_text(message, 200)}", file=sys.stderr)
    return 2


def _now() -> datetime:
    return datetime.now(timezone.utc)


def run_grant(args) -> int:
    try:
        cfg = config.load(Path(args.config) if getattr(args, "config", None) else None)
    except config.ConfigError as exc:
        return _fail(str(exc))
    if cfg.role != "air":
        return _fail("run this on the dispatcher host (role pro has no inbox)")
    raw = sys.stdin.buffer.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        return _fail(f"payload too large (> {MAX_BYTES} bytes)")
    try:
        payload = json.loads(raw.decode("utf-8"))
        sender = transport.LocalDrop(Inbox(cfg.inbox_dir, _now, uuid.uuid4), kind="grant")
        name = grant_send.submit(cfg, payload, sender)
    except (ValueError, OSError, grant_send.SendError) as exc:
        return _fail(str(exc))
    print(f"queued {name}")
    return 0
