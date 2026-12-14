#!/usr/bin/env python3
"""Owner script: give every PostToolUse hook a bounded timeout and wire read-dedupe.

Usage: apply_advisory_timeouts.py [--check] [settings_path]

Only ``hooks.PostToolUse`` is touched. Idempotent. Exit codes: 0 nothing to do or
applied, 1 ``--check`` found a change is needed, 3 refused (invalid JSON or the file
is not byte-stable under ``json.dumps(indent=2)``); nothing is written on 3.
Timeouts are seconds.
"""
from __future__ import annotations

import difflib
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

TIMEOUTS: Dict[str, int] = {
    "post-tool-use.sh": 5,
    "output_filter.py": 10,
    "batch-reads-nudge.py": 5,
    "context-budget-gate.py": 10,
    "web-park.py": 10,
    "team-event-log.py": 5,
    "loop-detect.py": 5,
    "post-edit-diagnostics.py": 10,
    "read-dedupe.py": 5,
}
DEFAULT_TIMEOUT = 10
MIN_TIMEOUT = 5
MAX_TIMEOUT = 10
DEDUPE_SCRIPT = "read-dedupe.py"
DEDUPE_MATCHER = "Read|Edit|Write|MultiEdit|NotebookEdit"
DEDUPE_COMMAND = (
    "bash -c 'ROOT=\"${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel 2>/dev/null "
    "|| pwd)}\"; python3 \"$ROOT/.claude/hooks/read-dedupe.py\"'"
)
EXIT_CHECK_DIRTY = 1
EXIT_REFUSED = 3
_SCRIPT_RE = re.compile(r"\.claude/hooks/([A-Za-z0-9._-]+)")


class RefusedError(Exception):
    """The settings file cannot be rewritten safely."""


def render(doc: Any) -> str:
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"


def load_stable(text: str) -> Dict[str, Any]:
    try:
        doc = json.loads(text)
    except ValueError as exc:
        raise RefusedError("invalid JSON: %s" % exc) from exc
    if not isinstance(doc, dict) or render(doc) != text:
        raise RefusedError("json round-trip is not byte-identical; plan amendment needed")
    return doc


def script_of(command: str) -> Optional[str]:
    found = _SCRIPT_RE.findall(command)
    return found[0] if found else None


def valid_timeout(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and (
        MIN_TIMEOUT <= value <= MAX_TIMEOUT
    )


def _hook_dicts(entries: List[Any]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for entry in entries:
        if isinstance(entry, dict):
            out.extend(h for h in entry.get("hooks", []) if isinstance(h, dict))
    return out


def apply(doc: Dict[str, Any]) -> None:
    """Mutate ``doc`` in place; touches hooks.PostToolUse only."""
    entries = doc.setdefault("hooks", {}).setdefault("PostToolUse", [])
    has_dedupe = False
    for hook in _hook_dicts(entries):
        name = script_of(str(hook.get("command", "")))
        has_dedupe = has_dedupe or name == DEDUPE_SCRIPT
        if not valid_timeout(hook.get("timeout")):
            hook["timeout"] = TIMEOUTS.get(name or "", DEFAULT_TIMEOUT)
    if not has_dedupe:
        entries.append({
            "matcher": DEDUPE_MATCHER,
            "hooks": [{
                "type": "command",
                "command": DEDUPE_COMMAND,
                "timeout": TIMEOUTS[DEDUPE_SCRIPT],
            }],
        })


def unified_diff(old: str, new: str, label: str) -> str:
    return "".join(difflib.unified_diff(
        old.splitlines(keepends=True), new.splitlines(keepends=True),
        fromfile=label, tofile=label + " (new)"))


def write_atomic(path: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".settings-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, str(path))
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def default_path() -> Path:
    return Path(__file__).resolve().parents[2] / "settings.json"


def main(argv: List[str]) -> int:
    check = "--check" in argv
    rest = [a for a in argv if a != "--check"]
    path = Path(rest[0]) if rest else default_path()
    old = path.read_text(encoding="utf-8")
    try:
        doc = load_stable(old)
    except RefusedError as exc:
        print("refused: %s" % exc, file=sys.stderr)
        return EXIT_REFUSED
    apply(doc)
    new = render(doc)
    if new == old:
        print("already applied")
        return 0
    sys.stdout.write(unified_diff(old, new, str(path)))
    if check:
        return EXIT_CHECK_DIRTY
    write_atomic(path, new)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
