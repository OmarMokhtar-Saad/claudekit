"""The one definition of "docs": what a `--scope none` receipt may change."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

# Exact allowlist, anchored at the repo top so the cwd never matters. CLAUDE.md, AGENTS.md and
# `.claude/` are not docs: agent instructions change behaviour.
EXCLUDE_PATHSPECS = (
    ":(top,exclude,glob)docs/**",
    ":(top,exclude,glob)changelog.d/**",
    ":(top,exclude,literal)README.md",
    ":(top,exclude,literal)CHANGELOG.md",
)


@dataclass(frozen=True)
class DocsDiff:
    empty: bool
    first_non_docs: Optional[str]
