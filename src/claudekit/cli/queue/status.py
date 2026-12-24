"""``ck queue status`` and ``ck queue show``: read only (``Store.load`` never writes)."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from claudekit.queue.alerts import outage_state
from claudekit.queue.batch import parse_iso
from claudekit.queue.checks import clean_text
from claudekit.queue.schema import to_dict
from claudekit.queue.schema_types import TERMINAL, Entry, Queue
from claudekit.queue.store import Store

CI_HELD_FRESH_S = 1800  # three CI recheck intervals


def _repos(store: Store, args) -> List[str]:
    return [args.repo] if args.repo else store.repos()


def _line(repo: str, entry: Entry, state: str = "") -> str:
    title = clean_text(entry.title, 200)
    return f"{repo} #{entry.pr} {state or entry.state} {title}"


def _landing(queue: Queue) -> Dict[str, str]:
    """Batch id to batch state."""
    return {batch.id: batch.state for batch in queue.batches}


def _row(repo: str, entry: Entry, about_to_land: bool) -> dict:
    row = {
        "repo": repo, "pr": entry.pr, "state": entry.state,
        "title": clean_text(entry.title, 200), "head_sha": entry.head_sha,
        "position": entry.position, "eta_s": entry.eta_s,
    }
    if about_to_land:
        row["would_land"] = True
    return row


def _pause_lines(repo: str, queue: Queue, now: datetime) -> List[str]:
    """Why this repo is not building or not judging CI; empty when nothing holds it."""
    out: List[str] = []
    if queue.paused:
        out.append(f"{repo}: paused by owner (typed /queue pause)")
    state = outage_state(queue)
    if state is not None:
        held = queue.outage or {}
        since = clean_text(str(held.get("since") or "unknown"), 40)
        reason = clean_text(str(held.get("reason") or "unknown"), 200)
        what = "runner check" if state == "suspect" else "paused, runner outage"
        out.append(f"{repo}: {what} since {since}: {reason}")
    seen = parse_iso(queue.actions_down_at)
    if seen is not None and (now - seen).total_seconds() < CI_HELD_FRESH_S:
        at = clean_text(str(queue.actions_down_at), 40)
        out.append(f"{repo}: CI held, GitHub Actions unhealthy (seen {at})")
    return out


def status(store: Store, args, is_mirror: bool, now: Optional[datetime] = None) -> int:
    now = now or datetime.now(timezone.utc)
    rows: List[dict] = []
    lines: List[str] = []
    held: List[str] = []
    mirror_at = "unknown"
    for repo in _repos(store, args):
        queue = store.load(repo)
        held.extend(_pause_lines(repo, queue, now))
        mirror_at = queue.stats.mirror_at or mirror_at
        landing = _landing(queue)
        open_entries = [e for e in queue.entries if e.state not in TERMINAL]
        for entry in sorted(open_entries, key=lambda e: e.enqueued_at):
            about_to_land = landing.get(entry.batch_id or "") == "would_land"
            lines.append(_line(repo, entry, "would_land" if about_to_land else ""))
            rows.append(_row(repo, entry, about_to_land))
    if args.json:
        print(json.dumps(rows, indent=2))
        return 0
    print("\n".join(held + (lines or ["queue empty"])))
    if is_mirror:
        print(f"mirror: {clean_text(mirror_at, 200)}")
    return 0


def _find(store: Store, args) -> List[Tuple[str, Entry]]:
    found = []
    for repo in _repos(store, args):
        for entry in store.load(repo).entries:
            if entry.pr == args.pr:
                found.append((repo, entry))
    return found


def show(store: Store, args) -> int:
    found = _find(store, args)
    if not found:
        print("not in queue", file=sys.stderr)
        return 1
    if len(found) > 1:
        repos = ", ".join(repo for repo, _ in found)
        print(f"ambiguous: PR in {repos}; pass --repo", file=sys.stderr)
        return 2
    repo, entry = found[0]
    if args.json:
        print(json.dumps({"repo": repo, "entry": to_dict(entry)}, indent=2))
        return 0
    print(_line(repo, entry))
    print(f"head {entry.head_sha}  author {clean_text(entry.author, 200)}  attempts {entry.attempts}")
    if entry.failure_reason:
        print(f"failure: {clean_text(entry.failure_reason, 200)}")
    for ev in entry.events:
        print(f"  {ev.id} {ev.at} {ev.state} {clean_text(ev.note, 500)}")
    return 0
