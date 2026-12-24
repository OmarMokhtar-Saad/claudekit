"""The I/O phase of a tick: one verdict per queued/ready entry, no store access."""
from __future__ import annotations

from typing import Callable, Dict, Optional, Protocol, Sequence, Tuple

from claudekit.queue import batch as bt
from claudekit.queue import eligibility as el
from claudekit.queue.dispatch_ports import Forge, PrFacts, StagingGit
from claudekit.queue.schema_types import Entry, Queue


class JudgePorts(Protocol):
    """Read at call time, so a port replaced after construction is honoured."""

    @property
    def forge(self) -> Forge: ...
    @property
    def git_for(self) -> Callable[[str], StagingGit]: ...
    @property
    def allow_paths(self) -> Callable[[str], Sequence[str]]: ...


class Judge:
    def __init__(self, ports: JudgePorts, rules: Callable[[Queue], el.Rules]) -> None:
        self.ports = ports
        self.rules = rules

    def _fetch_heavy(self, repo: str, trunk: str,
                     entry: Entry) -> Optional[Tuple[el.Heavy, str]]:
        """The heavy facts and the fetched trunk sha; None when the head moved."""
        git = self.ports.git_for(repo)
        base = git.fetch_trunk(trunk)
        if git.fetch_pr(entry.pr) != entry.head_sha:
            return None
        diff = git.diff(base, entry.head_sha)
        return el.Heavy(diff, tuple(self.ports.allow_paths(repo))), base

    def heavy(self, repo: str, trunk: str, entry: Entry) -> Optional[el.Heavy]:
        found = self._fetch_heavy(repo, trunk, entry)
        return found[0] if found else None

    def _heavy_reason(self, repo: str, trunk: str, entry: Entry, facts: PrFacts,
                      rules: el.Rules) -> Tuple[Optional[str], bool]:
        """(reason, diffed): the diff checks, then a test-merge against the same trunk."""
        found = self._fetch_heavy(repo, trunk, entry)
        if found is None:
            return "head_moved", False
        heavy, base = found
        reason = el.evaluate(entry, facts, trunk, rules, heavy)
        if reason is not None:
            return reason, False
        clean = self.ports.git_for(repo).merge_check(base, entry.head_sha)
        return ("merge_conflict" if clean is False else None), True

    def _actor(self, slug: str, pr: int) -> Callable[[str], Optional[str]]:
        return lambda label: self.ports.forge.label_actor(slug, pr, label)

    def judge(self, repo: str, queue: Queue, slug: str, facts: Dict[int, PrFacts]) -> list:
        rules, out = self.rules(queue), []
        busy = {m["pr"] for b in queue.batches if b.state in bt.ACTIVE for m in b.members}
        for e in queue.entries:
            f = facts.get(e.pr)
            if f is None or e.pr in busy or not (
                    e.state in ("queued", "ready") or (e.state, f.state) == ("failed", "merged")):
                continue
            verdict, diffed = el.accepted_labels(e, f, rules, self._actor(slug, e.pr)), False
            if e.batch_id:  # a would_land member only needs the open check
                reason = "not_open" if f.state != "open" else None
            else:
                reason = el.evaluate(e, f, queue.trunk, rules)
                if reason is None and el.needs_diff(e):
                    reason, diffed = self._heavy_reason(repo, queue.trunk, e, f, rules)
            out.append((e.pr, e.head_sha, e.state, f, verdict, reason, diffed))
        return out
