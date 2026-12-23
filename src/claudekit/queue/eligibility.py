"""Which queued PRs may become ``ready``. Pure: facts and diffs come in, a reason code goes out."""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from typing import Callable, FrozenSet, List, Optional, Sequence, Tuple

from claudekit.queue.dispatch_ports import DiffInfo, ForgeError, PrFacts
from claudekit.queue.schema_types import Entry
from claudekit.security.entropy import scan_diff

BINARY_FILE_LINES = 500
GATED_LABELS = ("hotfix", "auto-merge")
REASONS = (
    "not_open", "draft", "fork", "base_not_trunk", "author_not_owner", "head_changed",
    "red_batch", "already_would_land", "protected_paths", "diff_too_large", "secret_scan",
)
HEAVY_REASONS = ("protected_paths", "diff_too_large", "secret_scan")
_PROTECTED_DIRS = (".claude/hooks/", ".ai/decisions/", "decisions/")
_PROTECTED_FILES = (
    ".claude/settings.json",
    # the flaky-test quarantine policy: an agent must not loosen it and auto-land that
    "src/claudekit/queue/quarantine.py",
    "src/claudekit/queue/quarantine_pro.py",
    "src/claudekit/queue/quarantine_journal.py",
    "src/claudekit/queue/runner_report.py",
    "src/claudekit/queue/runner_retry.py",
    "src/claudekit/queue/eligibility.py",
)


@dataclass(frozen=True)
class Rules:
    owner_login: str
    bot_login: str = ""
    max_diff_lines: int = 2000
    max_diff_files: int = 200
    would_land_shas: FrozenSet[str] = frozenset()


@dataclass(frozen=True)
class Heavy:
    """Diff-based inputs, only available when promoting (or in dry-run)."""

    diff: DiffInfo
    allow_paths: Sequence[str] = field(default_factory=tuple)


@dataclass(frozen=True)
class LabelVerdict:
    labels: Tuple[str, ...]
    dropped: Tuple[str, ...]


def reason_code(reason: str) -> str:
    """``secret_scan:3`` -> ``secret_scan``."""
    return reason.split(":", 1)[0]


def _norm(path: str) -> str:
    text = unicodedata.normalize("NFC", path)
    while text.startswith("./"):
        text = text[2:]
    return unicodedata.normalize("NFC", text.casefold())


def is_protected(path: str) -> bool:
    """Case-insensitive, NFC-normalised match: the macOS clone is case-insensitive."""
    norm = _norm(path)
    return norm in _PROTECTED_FILES or any(norm.startswith(d) for d in _PROTECTED_DIRS)


def _same(a: str, b: str) -> bool:
    return a.casefold() == b.casefold()


def _cheap(entry: Entry, facts: PrFacts, trunk: str, rules: Rules) -> Optional[str]:
    checks = (
        ("not_open", facts.state != "open"),
        ("draft", facts.draft),
        ("fork", facts.fork),
        ("base_not_trunk", facts.base != trunk),
        ("author_not_owner", not _same(facts.author, rules.owner_login)),
        ("head_changed", facts.head_sha != entry.head_sha),
        ("red_batch", entry.failure_reason == "red_batch"),
        ("already_would_land", entry.head_sha in rules.would_land_shas),
    )
    return next((code for code, failed in checks if failed), None)


def needs_diff(entry: Entry) -> bool:
    """True when the diff checks must run on this head before it may be batched."""
    return entry.state == "queued" or entry.recheck


def _heavy(entry: Entry, heavy: Heavy, rules: Rules) -> Optional[str]:
    """An owner approval passes ``protected_paths`` only, and only for the approved commit."""
    diff = heavy.diff
    if entry.approved_sha != entry.head_sha and any(is_protected(p) for p in diff.paths):
        return "protected_paths"
    lines = diff.lines + diff.binary_files * BINARY_FILE_LINES
    if lines > rules.max_diff_lines or diff.files > rules.max_diff_files:
        return "diff_too_large"
    found = scan_diff(diff.text, list(heavy.allow_paths))
    return f"secret_scan:{len(found)}" if found else None


def evaluate(entry: Entry, facts: PrFacts, trunk: str, rules: Rules,
             heavy: Optional[Heavy] = None) -> Optional[str]:
    """First failing reason (see ``REASONS``) or None when the PR may be ready."""
    reason = _cheap(entry, facts, trunk, rules)
    if reason is None and heavy is not None:
        reason = _heavy(entry, heavy, rules)
    return reason


def accepted_labels(entry: Entry, facts: PrFacts, rules: Rules,
                    actor_of: Callable[[str], Optional[str]]) -> LabelVerdict:
    """Gated labels need an owner/bot actor unless already accepted; others pass through."""
    kept: List[str] = []
    dropped: List[str] = []
    trusted = [t for t in (rules.owner_login, rules.bot_login) if t]
    for label in facts.labels:
        if label not in GATED_LABELS or label in entry.labels:
            kept.append(label)
            continue
        try:
            actor = actor_of(label)
        except ForgeError:
            continue  # unknown: neither accepted nor dropped this tick
        if actor is not None and any(_same(actor, t) for t in trusted):
            kept.append(label)
        else:
            dropped.append(label)
    return LabelVerdict(tuple(kept), tuple(dropped))
