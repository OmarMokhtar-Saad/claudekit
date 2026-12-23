"""CI look-ahead: a ready PR whose required CI check failed is tested alone."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Dict, List, Mapping, Optional, Tuple

from claudekit.queue.dispatch_config import RepoCfg
from claudekit.queue.dispatch_ports import CiPort, ForgeError
from claudekit.queue.github_surface import CONTEXT
from claudekit.queue.schema_types import Entry, Queue

Writer = Callable[[Entry, Queue, str, str, datetime], None]
Hits = Dict[int, Tuple[str, ...]]  # pr -> failed required check names, sorted


@dataclass(frozen=True)
class Pick:
    members: List[Entry]
    red: Dict[int, Tuple[str, str]] = field(default_factory=dict)  # pr -> (head_sha, checks)

    def annotate(self, queue: Queue, live: Mapping[int, Entry], write: Writer,
                 now: datetime) -> None:
        """Inside the store transaction: the reason goes on each red PR's live entry."""
        alone = {e.pr for e in self.members}
        for pr, (head, checks) in self.red.items():
            entry = live.get(pr)
            if entry is None or entry.state != "ready" or entry.head_sha != head:
                continue
            if pr not in alone and entry.batch_id is not None:
                continue
            tail = "tested alone" if pr in alone else "held back, will be tested alone"
            write(entry, queue, entry.state, f"CI red ({checks}): {tail}", now)


class Lookahead:
    def __init__(self, ci: CiPort) -> None:
        self.ci = ci

    def red(self, repo: RepoCfg, picked: List[Entry]) -> Hits:
        counted = set(repo.required_checks) - {CONTEXT}
        out: Hits = {}
        for entry in picked:
            hits = counted.intersection(self.ci.member_ci(repo.slug, entry.head_sha).failed)
            if hits:
                out[entry.pr] = tuple(sorted(hits))
        return out


def _decide(picked: List[Entry], hits: Hits, note: Callable[[str], None]) -> Pick:
    if not hits:
        return Pick(picked)
    names = Counter(name for found in hits.values() for name in found)
    if len(hits) == len(picked) or max(names.values()) > 1:
        note("lookahead_repo_red:" + ",".join(sorted(names)))
        return Pick(picked)
    if picked[0].pr in hits:
        members = [picked[0]]
    else:
        members = [e for e in picked if e.pr not in hits]
    alone = {e.pr for e in members}
    red: Dict[int, Tuple[str, str]] = {}
    for entry in (e for e in picked if e.pr in hits):
        note(f"lookahead_{'isolate' if entry.pr in alone else 'held'}:{entry.pr}")
        red[entry.pr] = (entry.head_sha, ",".join(hits[entry.pr]))
    return Pick(members, red)


def narrow(lookahead: Optional[Lookahead], repo: RepoCfg, picked: List[Entry],
           note: Callable[[str], None]) -> Pick:
    """Which of ``picked`` join the batch. Advisory: any error keeps the pick unchanged."""
    if lookahead is None or not repo.required_checks or len(picked) < 2:
        return Pick(picked)
    try:
        hits = lookahead.red(repo, picked)
    except ForgeError as exc:
        note(f"lookahead_failed:{exc.reason}")
        return Pick(picked)
    except Exception as exc:  # advisory only: it must never stop a build
        note(f"lookahead_failed:{type(exc).__name__}")
        return Pick(picked)
    return _decide(picked, hits, note)
