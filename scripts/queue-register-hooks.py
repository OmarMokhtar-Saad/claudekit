#!/usr/bin/env python3
"""Owner-run: wire (or unwire) a queue hook in .claude/settings.json from its registry row.

Exit codes: 0 ok, 1 --check says not wired, 2 refusal (nothing written). Stdlib only, py3.9.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
HOOKS: Dict[str, Tuple[str, str]] = {
    "session": ("SessionStart", "queue-session"),
    "events": ("UserPromptSubmit", "queue-events"),
}
WRAPPER = ("bash -c 'ROOT=\"${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel 2>/dev/null"
           " || pwd)}\"; python3 \"$ROOT/.claude/hooks/%s\"%s'")


class Refusal(Exception):
    pass


def build_entry(row: dict) -> dict:
    args = row.get("args") or []
    extra = (" " + " ".join(args)) if args else ""
    command = WRAPPER % (row["file"], extra)
    return {"matcher": row["matcher"],
            "hooks": [{"type": "command", "command": command, "timeout": 10}]}


def _file_re(row: dict) -> "re.Pattern[str]":
    return re.compile(r"(?:^|/)" + re.escape(row["file"]) + r"(?=[\"'\s]|$)")


def _entry_wired(entry: object, row: dict) -> bool:
    if not isinstance(entry, dict):
        return False
    pattern = _file_re(row)
    return any(isinstance(h, dict) and pattern.search(str(h.get("command", "")))
               for h in entry.get("hooks", []))


def is_wired(settings: dict, event: str, row: dict) -> bool:
    return any(_entry_wired(e, row) for e in settings.get("hooks", {}).get(event, []))


def _dump(doc: object) -> str:
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"


def _load_strict(path: Path, strict: bool = True) -> dict:
    try:
        text = path.read_text(encoding="utf-8")
        doc = json.loads(text)
    except (OSError, ValueError) as exc:
        raise Refusal(f"{path}: unreadable: {exc}") from exc
    if not isinstance(doc, dict):
        raise Refusal(f"{path}: not a JSON object")
    if strict and _dump(doc) != text:
        raise Refusal(f"{path}: not in 2-space JSON format; refusing to rewrite unrelated lines")
    return doc


def _find_row(registry: Path, event: str, row_id: str) -> dict:
    try:
        rows = json.loads(registry.read_text(encoding="utf-8"))["events"][event]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise Refusal(f"{registry}: no {event} rows: {exc}") from exc
    for row in rows:
        if isinstance(row, dict) and row.get("id") == row_id:
            return row
    raise Refusal(f"{registry}: no {event} row with id {row_id}")


def _write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(str(tmp), str(path))


def _update_pending(path: Path, event: str, entry: dict, present: bool) -> None:
    if not path.exists():
        return
    doc = json.loads(path.read_text(encoding="utf-8"))
    entries: List[dict] = [e for e in doc.get(event, []) if e != entry]
    if present:
        entries.append(entry)
    if entries:
        doc[event] = entries
    else:
        doc.pop(event, None)
    _write_atomic(path, _dump(doc))


def _add(settings_path: Path, pending: Path, event: str, row: dict) -> str:
    settings = _load_strict(settings_path)
    if is_wired(settings, event, row):
        return "already wired"
    entry = build_entry(row)
    settings.setdefault("hooks", {}).setdefault(event, []).append(entry)
    _write_atomic(settings_path, _dump(settings))
    _update_pending(pending, event, entry, present=False)
    return "wired"


def _remove(settings_path: Path, pending: Path, event: str, row: dict) -> str:
    settings = _load_strict(settings_path)
    entries = settings.get("hooks", {}).get(event, [])
    kept = [e for e in entries if not _entry_wired(e, row)]
    if len(kept) != len(entries):
        settings["hooks"][event] = kept
        _write_atomic(settings_path, _dump(settings))
    _update_pending(pending, event, build_entry(row), present=True)
    return "removed" if len(kept) != len(entries) else "nothing to remove"


def _parse(argv: Optional[List[str]]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--hook", required=True, choices=sorted(HOOKS))
    ap.add_argument("--settings", type=Path, default=ROOT / ".claude" / "settings.json")
    ap.add_argument("--registry", type=Path,
                    default=ROOT / ".claude" / "hooks" / "dispatch-registry.json")
    ap.add_argument("--pending", type=Path,
                    default=ROOT / "tests" / "fixtures" / "owner_settings_pending.json")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--remove", action="store_true")
    mode.add_argument("--check", action="store_true")
    return ap.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = _parse(argv)
    event, row_id = HOOKS[args.hook]
    try:
        row = _find_row(args.registry, event, row_id)
        if args.check:
            settings = _load_strict(args.settings, strict=False)
            wired = is_wired(settings, event, row)
            print("wired" if wired else "not wired")
            return 0 if wired else 1
        action = _remove if args.remove else _add
        print(action(args.settings, args.pending, event, row))
    except Refusal as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
