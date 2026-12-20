"""``ck queue status`` and ``ck queue show``: read only (``Store.load`` never writes)."""
from __future__ import annotations

import json
import sys
from typing import List, Tuple

from claudekit.queue.checks import clean_text
from claudekit.queue.schema import to_dict
from claudekit.queue.schema_types import TERMINAL, Entry
from claudekit.queue.store import Store


def _repos(store: Store, args) -> List[str]:
    return [args.repo] if args.repo else store.repos()


def _line(repo: str, entry: Entry) -> str:
    title = clean_text(entry.title, 200)
    return f"{repo} #{entry.pr} {entry.state} {title}"


def status(store: Store, args, is_mirror: bool) -> int:
    rows: List[dict] = []
    lines: List[str] = []
    mirror_at = "unknown"
    for repo in _repos(store, args):
        queue = store.load(repo)
        mirror_at = queue.stats.mirror_at or mirror_at
        open_entries = [e for e in queue.entries if e.state not in TERMINAL]
        for entry in sorted(open_entries, key=lambda e: e.enqueued_at):
            lines.append(_line(repo, entry))
            rows.append({
                "repo": repo, "pr": entry.pr, "state": entry.state,
                "title": clean_text(entry.title, 200), "head_sha": entry.head_sha,
                "position": entry.position, "eta_s": entry.eta_s,
            })
    if args.json:
        print(json.dumps(rows, indent=2))
        return 0
    print("\n".join(lines) if lines else "queue empty")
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
