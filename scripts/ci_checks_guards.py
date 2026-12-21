"""Python ports of the inline bash guards in the CI `checks` job.

Each `guard_*(root)` returns problem lines (empty = ok) and prints nothing.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Iterator, List, Tuple

_HOOK_REF = re.compile(r"\.claude/hooks/([A-Za-z0-9_-]+\.sh)")

_BYPASS = re.compile(r"claude[^|]*--dangerously-skip-permissions")
_BYPASS_DIRS: Tuple[str, ...] = (
    ".claude/commands",
    ".claude/agents",
    ".claude/skills",
    ".claude/hooks",
    "templates",
)
_BYPASS_EXEMPT = "commands/loop-start.md"

_OPS_SCRIPTS: Tuple[str, ...] = ("review-record.py", "shared.py")

_USES_LINE = re.compile(r"^\s*(- )?uses:")
_USES_LOCAL = re.compile(r"uses:\s*\./")
_USES_PINNED = re.compile(r"uses:\s*\S+@[0-9a-f]{40}(\s|$)")


def _lines_under(root: Path, directory: str, pattern: str = "*") -> Iterator[Tuple[str, int, str]]:
    """Every (relative path, line number, line) under `directory`; a missing one is empty."""
    for path in sorted((root / directory).rglob(pattern)):
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for number, line in enumerate(text.split("\n"), start=1):
            yield path.relative_to(root).as_posix(), number, line


def _under_header(header: str, hits: List[str]) -> List[str]:
    return [header, *hits] if hits else []


def guard_settings_hooks(root: Path) -> List[str]:
    """`.claude/settings.json` is valid JSON and every hook it references exists."""
    try:
        text = (root / ".claude/settings.json").read_text(encoding="utf-8")
        json.loads(text)
    except (OSError, ValueError) as error:
        return [f".claude/settings.json is not readable JSON: {error}"]
    missing = [
        name
        for name in sorted(set(_HOOK_REF.findall(text)))
        if not (root / ".claude/hooks" / name).exists()
    ]
    return _under_header("Dangling hook references in settings.json:", missing)


def guard_no_skip_permissions(root: Path) -> List[str]:
    """No shipped asset invokes claude with the permission bypass flag."""
    hits = [
        f"{rel}:{number}:{line}"
        for directory in _BYPASS_DIRS
        for rel, number, line in _lines_under(root, directory)
        if _BYPASS.search(line) and _BYPASS_EXEMPT not in rel
    ]
    return _under_header("Forbidden --dangerously-skip-permissions invocation found:", hits)


def guard_ops_scripts(root: Path) -> List[str]:
    """The operations scripts the kit depends on are present."""
    return [
        f"missing operations script: .claude/operations/scripts/{name}"
        for name in _OPS_SCRIPTS
        if not (root / ".claude/operations/scripts" / name).is_file()
    ]


def guard_action_pins(root: Path) -> List[str]:
    """Every non-local workflow `uses:` is pinned to a full commit SHA."""
    hits = [
        f"{rel}:{number}:{line}"
        for rel, number, line in _lines_under(root, ".github/workflows")
        if _USES_LINE.match(line)
        and not _USES_LOCAL.search(line)
        and not _USES_PINNED.search(line)
    ]
    return _under_header(
        "Unpinned action refs (pin to a full commit SHA + '# vX.Y.Z' comment):", hits
    )


def guard_mcp_floating(root: Path) -> List[str]:
    """The MCP templates carry no `@latest` version."""
    hits = [
        f"{rel}:{number}:{line}"
        for rel, number, line in _lines_under(root, "templates/mcp")
        if "@latest" in line
    ]
    return _under_header(
        "Floating @latest ref under templates/mcp/ (pin an exact version):", hits
    )
