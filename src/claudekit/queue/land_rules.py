"""Pure landing rules: the allow-list, the oracle gate and the pre-push recheck."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional, Sequence

from claudekit.queue.dispatch_ports import PrFacts
from claudekit.queue.eligibility import GATED_LABELS
from claudekit.queue.schema_types import Batch, Entry

LAND_REPOS = frozenset({"claudekit"})
REASONS = ("paused", "member_not_open", "head_changed", "label_changed", "trunk_moved",
           "journal_mismatch", "sha_missing", "sha_mismatch", "not_ff")
CANCEL = tuple(r for r in REASONS if r != "paused")


@dataclass(frozen=True)
class LandFacts:
    paused: bool
    prs: Mapping[int, PrFacts]
    trunk_sha: str
    branch_sha: Optional[str]  # None = branch gone
    has_commit: bool
    is_ff: bool
    journal_sha: str  # the sha the oracle journal entry tested


def allowed(repo: str, slug: str) -> bool:
    parts = slug.split("/")
    return repo in LAND_REPOS and len(parts) == 2 and parts[1] == repo


def oracle_clears(entry: Any) -> bool:
    return bool(entry.state == "match" and entry.ci_verdict == "ok")


def _gated(labels: Sequence[str]) -> list:
    return sorted(label for label in labels if label in GATED_LABELS)


def _member_reason(member: Entry, facts: LandFacts) -> Optional[str]:
    pr = facts.prs.get(member.pr)
    if pr is None or pr.state != "open":
        return "member_not_open"
    if pr.head_sha != member.head_sha:
        return "head_changed"
    if _gated(pr.labels) != _gated(member.labels):
        return "label_changed"
    return None


def recheck(batch: Batch, members: Sequence[Entry], facts: LandFacts) -> Optional[str]:
    """First failing code from ``REASONS``, or None when the batch may land."""
    if facts.paused:
        return "paused"
    for code in ("member_not_open", "head_changed", "label_changed"):
        for member in members:
            if _member_reason(member, facts) == code:
                return code
    if facts.trunk_sha != batch.base_sha:
        return "trunk_moved"
    if facts.journal_sha != batch.staging_sha:
        return "journal_mismatch"
    if facts.branch_sha is None or not facts.has_commit:
        return "sha_missing"
    if facts.branch_sha != batch.staging_sha:
        return "sha_mismatch"
    if not facts.is_ff:
        return "not_ff"
    return None


def already_landed(batch: Batch, trunk_sha: str, is_ancestor: Callable[[str, str], bool]) -> bool:
    """Crash recovery: staging is trunk itself or already inside trunk."""
    return batch.staging_sha == trunk_sha or is_ancestor(batch.staging_sha, trunk_sha)
