"""``ck queue quarantine``: read-only view of the flaky-test list and its last waivers.

No add or remove subcommand on purpose: the owner edits the list file by hand.
"""
from __future__ import annotations

import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from claudekit.queue import config, quarantine
from claudekit.queue.checks import clean_text
from claudekit.queue.quarantine_journal import QuarantineJournal
from claudekit.queue.store import Store, StoreError

LIST_PATH = "~/.claude/queue/quarantine.json"  # fixed (CR M2): never derived from --config
HITS = 10


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _state(entry: Dict[str, str], listing: quarantine.Listing, today: date) -> str:
    if entry["test"] in listing.active:
        return "active"
    return "expired" if entry["expires"] < today.isoformat() else "not yet active"


def _entries(path: Path, repo: str, today: date) -> None:
    listing = quarantine.load(path, repo, today)
    if listing.error is not None:
        print(f"{repo}: list error: {listing.error} (list ignored)")
    elif not listing.entries:
        print(f"{repo}: no entries")
    for e in listing.entries:
        print(f"{repo}: {e['test']}  {_state(e, listing, today)}  expires {e['expires']}"
              f"  ({e['reason']})")


def _hits(journal: QuarantineJournal, repo: str) -> None:
    for hit in journal.recent_hits(repo, HITS):
        tests = hit.get("tests")
        names = ", ".join(map(str, tests)) if isinstance(tests, list) else ""
        line = (f"{repo}: hit {hit.get('at')} batch {hit.get('batch_id')} "
                f"{hit.get('section')}: {names}")
        print(clean_text(line, 500))


def run(args, list_path: Optional[Path] = None) -> int:
    path = list_path or Path(os.path.expanduser(LIST_PATH))
    try:
        if getattr(args, "root", None):
            read_dir, role, trunk = Path(args.root), "air", []
        else:
            cfg = config.load(Path(args.config) if args.config else None)
            read_dir, role, trunk = cfg.read_dir(), cfg.role, list(cfg.trunk)
        repos: List[str] = [args.repo] if args.repo else sorted(
            set(trunk) | set(Store(read_dir, _now).repos()))
        today = _now().date()
        present = os.path.lexists(path)
        if not present:
            print("quarantine list lives on the dispatcher machine (Air)"
                  if role == "pro" else "no quarantine list")
        elif not repos:
            error = quarantine.load(path, "", today).error
            print(f"list error: {error} (list ignored)" if error else "no repo known; pass --repo")
        journal = QuarantineJournal(read_dir / "quarantine.log", _now)
        for repo in repos:
            if present:
                _entries(path, repo, today)
            _hits(journal, repo)
    except (StoreError, config.ConfigError) as exc:
        print(f"queue quarantine: {exc}", file=sys.stderr)
        return 2
    return 0
