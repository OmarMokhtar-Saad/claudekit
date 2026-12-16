#!/usr/bin/env python3
"""read-dedupe.py - PostToolUse (advisory): one hint on the 3rd overlapping Read of a file.

WHY: re-reading lines already in context re-sends them every turn. loop-detect.py only sees
byte-identical repeats inside a 20-call window; this sees OVERLAPPING ranges (1-100, 50-149,
80-179), has no window, and clears on a write (Read, Edit, Read is legitimate).

WHAT: per session and file, `Read` records a line range (offset/limit; a bare Read is lines
1-2000, the default page). Edit/Write/MultiEdit/NotebookEdit clear that file. The 3rd read that
overlaps at least THRESHOLD retained ranges, then every EVERY-th such read, emits one hint.
State is one JSON file per session in .claude/hooks/.state/ (git-ignored), written atomically (under a lock when atomic_io is installed).

DELIVERY: `hookSpecificOutput.additionalContext` JSON on stdout (the only PostToolUse form the
model sees). Run it DIRECTLY from settings.json, not via dispatch.sh (which prefixes output).

Each Read stores a file signature (mtime, size); a changed signature resets that file's
count (Bash edits, git checkout). Advisory: exit 0 always, nothing on stderr, fails open.
`CK_NO_READ_DEDUPE=1` and `ECC_HOOK_PROFILE=minimal` silence it.
Wired in settings.json as a PostToolUse trial (matcher Read|Edit|Write|MultiEdit|NotebookEdit,
timeout 5 s). stdlib only, py3.9.
"""

import hashlib
import importlib.util
import json
import os
import sys
import time

THRESHOLD = 2
EVERY = 3
MAX_ROWS = 20
DEFAULT_LIMIT = 2000
MAX_PATHS = 200
READ_TOOLS = frozenset(("Read",))
WRITE_TOOLS = frozenset(("Edit", "Write", "MultiEdit", "NotebookEdit"))
PRUNE_DAYS = 14
PRUNE_MAX = 100


def _safe(value):
    raw = str(value or "")
    text = "".join(ch for ch in raw if ch.isalnum() or ch in "-_.")[:64]
    if raw and text != raw:  # a character was dropped or the id was cut: keep ids distinct
        digest = hashlib.sha256(raw.encode("utf-8", "replace")).hexdigest()[:8]
        return (text or "nosession") + "-" + digest
    return text or "nosession"


def _prune(state_dir, keep):
    """Delete read-dedupe state files older than PRUNE_DAYS (max PRUNE_MAX); fail open."""
    try:
        cutoff = time.time() - PRUNE_DAYS * 86400
        removed = 0
        for name in os.listdir(state_dir):
            if removed >= PRUNE_MAX:
                break
            full = os.path.join(state_dir, name)
            if not name.startswith("read-dedupe-") or full == keep:
                continue
            try:
                if os.stat(full).st_mtime < cutoff:
                    os.unlink(full)
                    removed += 1
            except OSError:
                continue
    except OSError:  # silent-ok: pruning old state is best effort; the read check still runs
        pass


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


def _state_from_text(text):
    try:
        data = json.loads(text)
        if isinstance(data, dict) and isinstance(data.get("paths"), dict):
            return data
    except (TypeError, ValueError):
        pass
    return {"paths": {}}


def _load(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return _state_from_text(handle.read())
    except OSError:
        return {"paths": {}}

LOCK_TIMEOUT = 2.0  # seconds; PostToolUse timeout is 5


def _locked_update():
    """atomic_io.locked_update loaded by path (no kit import), or None when absent."""
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        spec = importlib.util.spec_from_file_location(
            "ck_atomic_io", os.path.join(here, "..", "operations", "scripts", "atomic_io.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.locked_update
    except (OSError, ImportError, SyntaxError, AttributeError):
        return None


def _lock_timeout():
    """CK_STATE_LOCK_TIMEOUT seconds, clamped 0.1-30; any parse error -> 2.0."""
    try:
        return min(30.0, max(0.1, float(os.environ.get("CK_STATE_LOCK_TIMEOUT") or LOCK_TIMEOUT)))
    except ValueError:
        return LOCK_TIMEOUT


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


def observe(state, kind, key, rng, sig=None):
    """Update `state` in place for one call; return the hint text, or "" for none."""
    paths = state["paths"]
    if kind == "write":
        paths.pop(key, None)  # WRITE-CLEARS
        return ""
    start, end = rng
    entry = _entry(paths, key)
    old_sig = entry.get("sig")
    if sig is not None and isinstance(old_sig, list) and old_sig != sig:
        entry.update({"reads": 0, "q": 0, "rows": []})  # file changed on disk since last Read
    if sig is not None:
        entry["sig"] = sig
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


_FAILED_PREFIXES = ("File does not exist", "<tool_use_error>")


def _failed(payload):
    """A Read that returned an error (UNVERIFIED shape: tolerant match, see changelog)."""
    resp = payload.get("tool_response")
    if isinstance(resp, dict):
        return bool(resp.get("is_error") or resp.get("error"))
    return isinstance(resp, str) and resp.startswith(_FAILED_PREFIXES)


def _signature(payload, key):
    """[st_mtime_ns, st_size] of the file, or None on any error (never clears)."""
    try:
        cwd = payload.get("cwd")
        base = cwd if isinstance(cwd, str) and cwd else os.getcwd()
        st = os.stat(os.path.join(base, key))
        return [st.st_mtime_ns, st.st_size]
    except (OSError, ValueError):
        return None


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
        if _failed(payload):
            return None
        return "read", key, _range(tool_input), _signature(payload, key)
    return None


def _record(path, call):
    """Update the session state; return the hint ("" = none). Hint decided inside the lock."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    locked_update = _locked_update()
    if locked_update is None:
        state = _load(path)
        note = observe(state, *call)
        _save(path, state)
        return note
    box = {}

    def fn(text):
        state = _state_from_text(text)
        box["note"] = observe(state, *call)
        return json.dumps(state)

    try:
        locked_update(path, fn, _lock_timeout())
    except TimeoutError:
        return ""  # only a delayed hint
    except OSError:
        pass  # read-only state dir must not cost the hint
    return box.get("note", "")


def main():
    if os.environ.get("CK_NO_READ_DEDUPE") == "1":
        return 0
    if os.environ.get("ECC_HOOK_PROFILE") == "minimal":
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
        if not os.path.exists(path):
            _prune(os.path.dirname(path), path)
        note = _record(path, call)
        if note:
            _emit(note)
    except Exception:  # advisory: never break the session
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
