"""``ck queue oracle``: the G1 counter (read), the timeout preflight, owner-typed restart/retry."""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Tuple

ACTIONS = ("report", "preflight", "restart", "retry")


class UsageError(Exception):
    pass


def add_parsers(qsub, common) -> None:
    p = qsub.add_parser("oracle", parents=[common],
                        help="G1 oracle: counter, timeout preflight, owner-typed restart/retry")
    p.add_argument("action", nargs="?", default="report", choices=ACTIONS)
    p.add_argument("parent", nargs="?", help="retry: the parent batch id")
    p.add_argument("--json", action="store_true", help="Machine-readable output")
    p.add_argument("--yes", action="store_true", help="restart/retry: confirm (needs a terminal)")
    p.add_argument("--wait", type=float, default=120.0, help="restart/retry: seconds to wait for a tick")
    p.add_argument("--runner-config", metavar="FILE", help="preflight: Pro runner config file")


def _resolve(args) -> Tuple[Path, Optional[Any]]:
    """``(read dir, queue config or None)``; ``--root`` means read-only, no config."""
    if args.root:
        return Path(args.root), None
    from claudekit.queue import config

    where = Path(args.config or os.path.expanduser(config.DEFAULT_CONFIG))
    if not where.exists():
        raise UsageError(f"queue config not found: {where}; use --root for a read-only report")
    cfg = config.load(where)
    return cfg.read_dir(), cfg


def _repo(args, read_dir: Path) -> str:
    if args.repo:
        return args.repo
    found = sorted(p.stem for p in (read_dir / "oracle").glob("*.json"))
    if len(found) != 1:
        raise UsageError("queue oracle: pass --repo (need exactly one repo)")
    return found[0]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _journal(read_dir: Path, repo: str):
    from claudekit.queue import checks
    from claudekit.queue.oracle_store import Journal, OracleStore

    return OracleStore(read_dir / "oracle").load(repo) or Journal(repo, checks.iso_utc(_now()))


def _report(args, read_dir: Path, repo: str) -> int:
    from claudekit.queue import oracle_report

    report = oracle_report.summarize(_journal(read_dir, repo), _now())
    print(json.dumps(oracle_report.as_dict(report), indent=2, sort_keys=True)
          if args.json else oracle_report.render(report))
    return 1 if report.g1 == "FAIL" else 0


def _preflight(args, read_dir: Path, repo: str) -> int:
    from dataclasses import asdict

    from claudekit.queue import oracle_preflight, runner_config
    from claudekit.queue.schema_types import Queue
    from claudekit.queue.store import Store, StoreError

    try:
        queue = Store(read_dir, _now).load(repo)
    except StoreError:
        queue = Queue(repo=repo)
    path = Path(args.runner_config or runner_config.DEFAULT_CONFIG)
    res = oracle_preflight.check_timeout(path, queue)
    print(json.dumps(asdict(res), sort_keys=True) if args.json else res.reason)
    return 0 if res.ok else 1


def run(args, io: Optional[Any] = None) -> int:
    from claudekit.queue import config
    from claudekit.queue.oracle_store import OracleStoreError
    from claudekit.queue.store import StoreError

    try:
        read_dir, cfg = _resolve(args)
        repo = _repo(args, read_dir)
        if args.action in ("restart", "retry"):
            from claudekit.cli.queue import oracle_write

            return oracle_write.run_write(args, cfg, repo, io or oracle_write.TtyIo())
        return (_preflight if args.action == "preflight" else _report)(args, read_dir, repo)
    except (UsageError, config.ConfigError, OracleStoreError, StoreError) as exc:
        print(f"queue oracle: {exc}", file=sys.stderr)
        return 2
