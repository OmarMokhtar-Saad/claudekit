"""Owner-typed oracle writes (OD3): ``restart`` and ``retry`` need a terminal, ``--yes``, the Air."""
from __future__ import annotations

import getpass
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from claudekit.queue import oracle_lock, oracle_report
from claudekit.queue.oracle_store import OracleStore


class TtyIo:
    """The real terminal checks; tests pass a fake with the same two methods."""

    def isatty_in(self) -> bool:
        return sys.stdin.isatty()

    def isatty_out(self) -> bool:
        return sys.stdout.isatty()


def _tty_name() -> Optional[str]:
    try:
        return os.ttyname(sys.stdin.fileno())
    except (OSError, ValueError, AttributeError):
        return None


def refusal(args, cfg: Optional[Any], io: Any) -> Optional[str]:
    """Why this attempt is refused, or None when every OD3 condition holds."""
    if cfg is None:
        return "root_read_only"
    if cfg.role != "air":
        return "not_air"
    if not args.yes:
        return "needs_yes"
    if not (io.isatty_in() and io.isatty_out()):
        return "needs_tty"
    return None


def _audit(args, cfg: Optional[Any], repo: str, outcome: str) -> None:
    root = (cfg.state_dir if cfg is not None else Path(args.root)) / "oracle"
    oracle_lock.audit(root, {
        "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "action": args.action,
        "repo": repo, "parent": args.parent, "user": getpass.getuser(), "tty": _tty_name(),
        "outcome": outcome})


def _do(args, cfg: Any, repo: str) -> bool:
    store, now, by = OracleStore(cfg.state_dir / "oracle"), datetime.now(timezone.utc), getpass.getuser()
    if args.action == "retry":
        return store.retry(repo, args.parent, now, by)
    journal = store.ensure(repo, now)
    summary = oracle_report.as_dict(oracle_report.summarize(journal, now))
    summary["reason"] = "owner restart"
    store.restart(repo, now, summary, by)
    return True


def run_write(args, cfg: Optional[Any], repo: str, io: Any) -> int:
    why = refusal(args, cfg, io)
    if why is None and args.action == "retry" and not args.parent:
        why = "needs_parent"
    if why is not None:
        _audit(args, cfg, repo, f"refused:{why}")
        hint = "restart/retry are owner-typed only" if why == "needs_tty" else why
        print(f"queue oracle: {why}: {hint}", file=sys.stderr)
        return 2
    assert cfg is not None  # refusal() returns root_read_only for a missing config
    try:
        with oracle_lock.exclusive(cfg.state_dir, args.wait, time.sleep, time.monotonic):
            changed = _do(args, cfg, repo)
    except oracle_lock.OracleBusy:
        _audit(args, cfg, repo, "refused:busy")
        print("queue oracle: dispatcher is mid-tick, re-run in a minute", file=sys.stderr)
        return 2
    _audit(args, cfg, repo, "done" if changed else "refused:nothing_to_retry")
    print(f"oracle {args.action}: {'done' if changed else 'nothing to retry'}")
    return 0 if changed else 2
