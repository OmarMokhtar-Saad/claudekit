#!/usr/bin/env python3
"""read-dedupe.py - PostToolUse (advisory): one hint on the 3rd overlapping Read of a file.

WHY: re-reading lines already in context re-sends them every turn. loop-detect.py only sees
byte-identical repeats inside a 20-call window; this sees OVERLAPPING ranges (1-100, 50-149,
80-179), has no window, and clears on a write (Read, Edit, Read is legitimate).

WHAT: per session and file, `Read` records a line range (offset/limit; a bare Read is lines
1-2000, the default page). Edit/Write/MultiEdit/NotebookEdit clear that file. The 3rd read that
overlaps at least THRESHOLD retained ranges, then every EVERY-th such read, emits one hint.
State is one JSON file per session in .claude/hooks/.state/ (git-ignored), written atomically.

DELIVERY: `hookSpecificOutput.additionalContext` JSON on stdout (the only PostToolUse form the
model sees). Run it DIRECTLY from settings.json, not via dispatch.sh (which prefixes output).

Advisory: exit 0 always, nothing on stderr, fails open. `CK_NO_READ_DEDUPE=1` silences it.
SHIPS UNWIRED (settings.json is owner-only). Owner wiring: add a PostToolUse command
`python3 "$ROOT/.claude/hooks/read-dedupe.py"` with matcher `Read|Edit|Write|MultiEdit|
NotebookEdit`, then remove the UNWIRED entry in tests/test_structure.py. stdlib only, py3.9.
"""

import json
import os
import sys

THRESHOLD = 2
EVERY = 3
MAX_ROWS = 20
DEFAULT_LIMIT = 2000
MAX_PATHS = 200
READ_TOOLS = frozenset(("Read",))
WRITE_TOOLS = frozenset(("Edit", "Write", "MultiEdit", "NotebookEdit"))


def _safe(value):
    text = "".join(ch for ch in str(value or "") if ch.isalnum() or ch in "-_.")[:64]
    return text or "nosession"


def _norm(tool_input):
    raw = tool_input.get("file_path") or tool_input.get("notebook_path")
    if not isinstance(raw, str) or not raw:
        return ""
    return os.path.normpath(raw)


def _positive(value):
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _range(tool_input):
    offset = tool_input.get("offset")
    limit = tool_input.get("limit")
    start = offset if _positive(offset) else 1
    end = start + (limit if _positive(limit) else DEFAULT_LIMIT) - 1
    return start, end


def _overlaps(left_start, left_end, right_start, right_end):
    return left_start <= right_end and right_start <= left_end


def _state_path(session):
    root = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    return os.path.join(root, ".claude", "hooks", ".state", "read-dedupe-%s.json" % session)


def _load(path):
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        if isinstance(data, dict) and isinstance(data.get("paths"), dict):
            return data
    except (OSError, ValueError):
        pass
    return {"paths": {}}


def _save(path, state):
    tmp = "%s.%d.tmp" % (path, os.getpid())
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(state, handle)
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def _entry(paths, key):
    entry = paths.pop(key, None)
    ok = (isinstance(entry, dict) and isinstance(entry.get("rows"), list)
          and isinstance(entry.get("reads"), int) and isinstance(entry.get("q"), int))
    return entry if ok else {"reads": 0, "q": 0, "rows": []}


def _count_overlaps(rows, start, end):
    total = 0
    for row in rows:
        try:
            if _overlaps(row["start"], row["end"], start, end):
                total += 1
        except (KeyError, TypeError):
            continue
    return total


def observe(state, kind, key, rng):
    """Update `state` in place for one call; return the hint text, or "" for none."""
    paths = state["paths"]
    if kind == "write":
        paths.pop(key, None)  # WRITE-CLEARS
        return ""
    start, end = rng
    entry = _entry(paths, key)
    entry["reads"] += 1
    if _count_overlaps(entry["rows"], start, end) >= THRESHOLD:
        entry["q"] += 1
    entry["rows"] = (entry["rows"] + [{"start": start, "end": end}])[-MAX_ROWS:]
    paths[key] = entry
    while len(paths) > MAX_PATHS:
        paths.pop(next(iter(paths)))
    if entry["q"] >= 1 and (entry["q"] - 1) % EVERY == 0:
        return ("[ck read-dedupe] %s lines %d-%d read %d times this session with no edit "
                "between. If it is still in your context, use it; if you need a spot, Grep "
                "or read a narrow range. Ignore after a context compaction. Silence with "
                "CK_NO_READ_DEDUPE=1." % (key, start, end, entry["reads"]))
    return ""


def _envelope(note):
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse",
                                              "additionalContext": note}})


def _emit(note):
    sys.stdout.write(_envelope(note) + "\n")


def _classify(payload):
    tool = payload.get("tool_name")
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    key = _norm(tool_input)
    if not key:
        return None
    if tool in WRITE_TOOLS:
        return "write", key, None
    if tool in READ_TOOLS:
        return "read", key, _range(tool_input)
    return None


def main():
    if os.environ.get("CK_NO_READ_DEDUPE"):
        return 0
    try:
        payload = json.loads(sys.stdin.read())
        if not isinstance(payload, dict):
            return 0
        call = _classify(payload)
        if call is None:
            return 0
        session = _safe(payload.get("session_id"))
        path = _state_path(session)
        state = _load(path)
        note = observe(state, *call)
        _save(path, state)
        if note:
            _emit(note)
    except Exception:  # advisory: never break the session
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
