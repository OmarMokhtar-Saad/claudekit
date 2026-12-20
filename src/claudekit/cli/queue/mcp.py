"""``ck queue mcp``: serve the read-only queue tools over stdio (binary streams, no writes)."""
from __future__ import annotations

import sys


def run(args) -> int:
    from datetime import datetime, timezone
    from pathlib import Path

    from claudekit.queue import config
    from claudekit.queue.mcp_server import serve
    from claudekit.queue.mcp_tools import Context
    from claudekit.queue.store import Store

    try:
        if args.root:
            read_dir, is_mirror = Path(args.root), False
        else:
            cfg = config.load(Path(args.config) if args.config else None)
            read_dir, is_mirror = cfg.read_dir(), cfg.role == "pro"
    except config.ConfigError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    store = Store(read_dir, lambda: datetime.now(timezone.utc))
    return serve(sys.stdin.buffer, sys.stdout.buffer, Context(store, is_mirror))
