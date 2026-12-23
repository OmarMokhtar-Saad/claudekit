"""``ck queue``: read-only view of the PR queue store. Heavy imports stay inside ``run``."""
from __future__ import annotations

import argparse
import sys

from claudekit.cli.queue import command, oracle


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
    enq = qsub.add_parser("enqueue", help="Air: drop an enqueue request from stdin into the inbox")
    enq.add_argument("--json", nargs="?", const="-", choices=("-",), required=True,
                     help="Read the JSON payload from stdin (the ssh call passes '-')")
    enq.add_argument("--config", metavar="FILE", help="Queue config file (role and dirs)")
    dry = qsub.add_parser("dry-run", help="Ask for a test-only run of a PR; nothing lands")
    dry.add_argument("pr", type=int, nargs="?", help="PR number (> 0)")
    dry.add_argument("--sha", help="Commit to test, 40 hex (default: local HEAD)")
    dry.add_argument("--repo", help="Repo (default: the only configured one)")
    dry.add_argument("--json", nargs="?", const="-", choices=("-",), required=False,
                     help="Air: read the JSON request from stdin")
    dry.add_argument("--config", metavar="FILE", help="Queue config file (role and dirs)")
    board = qsub.add_parser("board", help="Render the queue board as one HTML file")
    board.add_argument("--root", metavar="DIR", help="Read this state dir; skips config loading")
    board.add_argument("--config", metavar="FILE", help="Queue config file (role and dirs)")
    board.add_argument("--out", metavar="FILE", help="Write the page here (default: stdout)")
    quar = qsub.add_parser("quarantine", help="Show the flaky-test quarantine list (read-only)")
    quar.add_argument("--config", metavar="FILE", help="Queue config file (role and dirs)")
    quar.add_argument("--repo", help="Only this repo")
    quar.add_argument("--root", metavar="DIR", help="Read this state dir; skips config loading")
    disp = qsub.add_parser("dispatch", help="Air dispatcher tick, or --dry-run plan of the next batch")
    disp.add_argument("--dry-run", action="store_true", help="Print the plan; change nothing")
    disp.add_argument("--root", metavar="DIR", help="State dir (dry-run; may hold .facts.json)")
    disp.add_argument("--config", metavar="FILE", help="Queue config file")
    disp.add_argument("--repo", help="Only this repo")
    serve = qsub.add_parser("mirror-serve", help="Air forced command: serve the state dir to rsync")
    serve.add_argument("--dir", required=True, metavar="DIR")
    mkey = qsub.add_parser("mirror-key", help="Render or install the restricted mirror key line")
    mkey.add_argument("--pubkey", metavar="FILE")
    mkey.add_argument("--ck", metavar="PATH")
    mkey.add_argument("--dir", metavar="DIR")
    mkey.add_argument("--authorized-keys", metavar="FILE")
    mkey.add_argument("--check", metavar="FILE", help="Check an authorized_keys file")
    mpull = qsub.add_parser("mirror-pull", help="Pro: pull the Air state mirror with rsync")
    mpull.add_argument("--host", required=True)
    mpull.add_argument("--user")
    mpull.add_argument("--key", required=True, metavar="FILE")
    mpull.add_argument("--src", required=True, metavar="DIR")
    mpull.add_argument("--dest", required=True, metavar="DIR")
    command.add_parsers(qsub, common)
    oracle.add_parsers(qsub, common)
    rcpt = sub.add_parser("receipt", help="Record or check the test receipt for HEAD")
    rcpt.add_argument("--check", action="store_true", help="Print ok or the reason; exit 0/1")
    rcpt.add_argument("--scope", default="full", choices=("affected", "full", "none"))
    rcpt.add_argument("--cmd", help="Test command to run (needed for affected/full)")
    rcpt.add_argument("--timeout", type=float, default=1800.0, help="Seconds for the test command")
    shp = sub.add_parser("ship", help="Check, push, open the PR and enqueue it")
    shp.add_argument("--work-id", metavar="ID", help="Work id (default: session, branch or new)")
    shp.add_argument("--dry-run", action="store_true", help="Run the checks only; change nothing")
    shp.add_argument("--config", metavar="FILE", help="Queue config file (role and dirs)")


def run_receipt(args) -> int:
    from claudekit.cli.queue import ship

    return ship.run_receipt_cmd(args)


def run_ship(args) -> int:
    from claudekit.cli.queue import ship

    return ship.run_ship(args)


def run(args) -> int:
    if args.queue_cmd in command.NAMES:
        return command.dispatch(args)
    if args.queue_cmd == "enqueue":
        from claudekit.cli.queue import ship

        return ship.run_enqueue(args)
    if args.queue_cmd == "dry-run":
        from claudekit.cli.queue import dry_run

        return dry_run.run(args)
    if args.queue_cmd in ("runner", "runner-work"):
        from claudekit.cli.queue import runner

        return runner.run_cli(args)
    if args.queue_cmd == "dispatch":
        from claudekit.cli.queue import dispatch

        return dispatch.run(args)
    if args.queue_cmd == "quarantine":
        from claudekit.cli.queue import quarantine

        return quarantine.run(args)
    if args.queue_cmd == "oracle":
        return oracle.run(args)
    if args.queue_cmd in ("mirror-serve", "mirror-key", "mirror-pull"):
        from claudekit.cli.queue import mirror

        return mirror.run(args)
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
