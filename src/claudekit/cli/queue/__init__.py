"""``ck queue``: read-only view of the PR queue store. Heavy imports stay inside ``run``."""
from __future__ import annotations

import argparse
import sys


def add_parser(sub) -> None:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", metavar="DIR", help="Read this state dir; skips config loading")
    common.add_argument("--config", metavar="FILE", help="Queue config file (role and dirs)")
    common.add_argument("--repo", help="Only this repo")
    jsonp = argparse.ArgumentParser(add_help=False)
    jsonp.add_argument("--json", action="store_true", help="Machine-readable output")

    p = sub.add_parser("queue", help="PR queue: read-only status of the owner's merge queue")
    qsub = p.add_subparsers(dest="queue_cmd", required=True)
    qsub.add_parser("status", parents=[common, jsonp], help="Open queue entries")
    qsub.add_parser("line", parents=[common], help="One-line queue summary for the statusline")
    show = qsub.add_parser("show", parents=[common, jsonp], help="One PR with its events")
    show.add_argument("pr", type=int, help="PR number (> 0)")
    runner = qsub.add_parser("runner", help="Pro runner forced command (reads SSH_ORIGINAL_COMMAND)")
    runner.add_argument("--config", metavar="FILE", help="Runner config file")
    work = qsub.add_parser("runner-work", help=argparse.SUPPRESS)
    work.add_argument("--job", required=True, metavar="FILE")
    work.add_argument("--config", metavar="FILE")
    mcp = qsub.add_parser("mcp", help="Read-only MCP server (stdio) over the queue")
    mcp.add_argument("--root", metavar="DIR", help="Read this state dir; skips config loading")
    mcp.add_argument("--config", metavar="FILE", help="Queue config file (role and dirs)")
    board = qsub.add_parser("board", help="Render the queue board as one HTML file")
    board.add_argument("--root", metavar="DIR", help="Read this state dir; skips config loading")
    board.add_argument("--config", metavar="FILE", help="Queue config file (role and dirs)")
    board.add_argument("--out", metavar="FILE", help="Write the page here (default: stdout)")


def run(args) -> int:
    if args.queue_cmd in ("runner", "runner-work"):
        from claudekit.cli.queue import runner

        return runner.run_cli(args)
    if args.queue_cmd == "mcp":
        from claudekit.cli.queue import mcp

        return mcp.run(args)
    from datetime import datetime, timezone
    from pathlib import Path

    from claudekit.cli.queue import board, line, status
    from claudekit.queue import config
    from claudekit.queue.store import Store, StoreError

    try:
        if args.root:
            read_dir, is_mirror = Path(args.root), False
        else:
            cfg = config.load(Path(args.config) if args.config else None)
            read_dir, is_mirror = cfg.read_dir(), cfg.role == "pro"
        store = Store(read_dir, lambda: datetime.now(timezone.utc))
        if args.queue_cmd == "line":
            return line.show_line(store, args, is_mirror)
        if args.queue_cmd == "board":
            return board.run(store, args)
        if args.queue_cmd == "show":
            if args.pr <= 0:
                print("queue show: PR must be > 0", file=sys.stderr)
                return 2
            return status.show(store, args)
        return status.status(store, args, is_mirror)
    except (StoreError, config.ConfigError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
