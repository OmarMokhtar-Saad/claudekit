#!/usr/bin/env python3
"""Advisory hook: warn before Claude Code cuts the MEMORY.md index (200 lines / ~25 KB).

SessionStart tells the model; Stop tells the user, only if the index grew this session.
Fail-open on the hook path; `--probe` reports which memory dir it resolved (exit 3 = none).
Stdlib only, no kit imports, so it can be copied to a user-level hooks dir.
"""
import importlib.util
import json
import os
import sys
import tempfile

INDEX_CUT_LINES = 200  # documented: first 200 lines; an observed 199 is UNCONFIRMED
#                        (see tests/test_memory_budget_followups.py)
INDEX_CUT_BYTES = 25000  # platform cut; byte-exactness UNVERIFIED, hence one constant
KEEP_SESSIONS = 200
DOC = "docs/LEARNING_LOOP.md"


def warn_pct():
    try:
        value = int(os.environ.get("CK_MEMORY_WARN_PCT") or 80)
    except ValueError:
        return 80
    return value if 1 <= value <= 100 else 80


def measure(path):
    with open(path, "rb") as fh:
        data = fh.read()
    return len(data.splitlines()), len(data)


def level(lines, size):
    if lines > INDEX_CUT_LINES or size > INDEX_CUT_BYTES:
        return "over"
    pct = warn_pct()
    if lines * 100 >= INDEX_CUT_LINES * pct or size * 100 >= INDEX_CUT_BYTES * pct:
        return "warn"
    return "ok"


def find_memory_dir(payload, flag=None):
    if flag:
        return flag, "flag"
    env = os.environ.get("CK_MEMORY_DIR")
    if env:
        return env, "env"
    tp = payload.get("transcript_path")
    if isinstance(tp, str) and tp:
        cand = os.path.join(os.path.dirname(tp), "memory")
        if os.path.isdir(cand):
            return cand, "transcript"
    return None, "none"


def resolve(payload, flag=None):
    """Return (dir, source, lines, bytes, level); level None when no MEMORY.md is found."""
    mdir, source = find_memory_dir(payload, flag)
    index = os.path.join(mdir, "MEMORY.md") if mdir else ""
    if not index or not os.path.isfile(index):
        return mdir, source, 0, 0, None
    lines, size = measure(index)
    return mdir, source, lines, size, level(lines, size)


def message(lines, size, lvl):
    head = "MEMORY.md index: %d lines / %d bytes (cut at %d lines / %d bytes)." % (
        lines, size, INDEX_CUT_LINES, INDEX_CUT_BYTES)
    tail = ' See %s "Keeping MEMORY.md under the cut".' % DOC
    if lvl == "over":
        hidden = max(lines - INDEX_CUT_LINES, 0)
        return head + " Past the cut: %d lines are NOT loaded." % hidden + tail
    return head + " Not yet truncated, but near the cut." + tail


def state_dir():
    return os.environ.get("CK_MEMORY_STATE_DIR") or os.path.join(
        tempfile.gettempdir(), "claudekit-memory-budget-%d" % os.getuid())


def _mine(path):
    return os.stat(path).st_uid == os.getuid()


def load_state():
    """Snapshots by session; {} when the dir/file is missing, foreign-owned or malformed."""
    base = state_dir()
    path = os.path.join(base, "state.json")
    try:
        if not (os.path.isdir(base) and _mine(base) and os.path.isfile(path) and _mine(path)):
            return {}
        with open(path) as fh:
            data = json.load(fh)
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}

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


def _next_state(state, session, lines, size, only_if_grew):
    """(new state or None for no write, grew)."""
    did_grow = grew(state.get(session), lines, size)
    if only_if_grew and not did_grow:
        return None, did_grow
    state.pop(session, None)
    state[session] = [lines, size]
    state = dict(list(state.items())[-KEEP_SESSIONS:])
    return state, did_grow


def save_state(session, lines, size, only_if_grew=False):
    """Record the snapshot under a lock; return whether the index grew since the last one."""
    base = state_dir()
    os.makedirs(base, mode=0o700, exist_ok=True)
    if not _mine(base):
        return False
    os.chmod(base, 0o700)
    path = os.path.join(base, "state.json")
    locked_update = _locked_update()
    if locked_update is None:
        new, did_grow = _next_state(load_state(), session, lines, size, only_if_grew)
        if new is not None:
            tmp = os.path.join(base, "state.json.%d" % os.getpid())
            with open(tmp, "w") as fh:
                json.dump(new, fh)
            os.replace(tmp, path)
        return did_grow
    trusted = os.path.isfile(path) and _mine(path)
    box = {"grew": False}

    def fn(text):
        data = _parse_state(text) if trusted else {}
        new, box["grew"] = _next_state(data, session, lines, size, only_if_grew)
        return None if new is None else json.dumps(new)

    try:
        locked_update(path, fn, _lock_timeout())
    except TimeoutError:
        return False  # skipped: one lost update, never a block
    except OSError:
        pass  # the decision is already in box
    return box["grew"]


def _parse_state(text):
    try:
        data = json.loads(text) if text else {}
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def grew(prev, lines, size):
    return (
        isinstance(prev, list)
        and len(prev) == 2
        and all(isinstance(x, int) for x in prev)
        and (lines > prev[0] or size > prev[1])
    )


def _remember(session, lines, size):
    """Best-effort baseline write: a read-only state dir must never cost the warning."""
    try:
        save_state(session, lines, size)
    except Exception:  # fail-open by design (hook is on the silent-failure allowlist)
        return


def _remember_if_grew(session, lines, size):
    try:
        return save_state(session, lines, size, only_if_grew=True)
    except Exception:  # fail-open by design (hook is on the silent-failure allowlist)
        return False


def hook(event, payload):
    _dir, _src, lines, size, lvl = resolve(payload)
    if lvl is None:
        return None
    session = str(payload.get("session_id") or "")
    if event == "SessionStart":
        out = None
        if lvl != "ok":
            out = {"hookSpecificOutput": {"hookEventName": "SessionStart",
                                          "additionalContext": message(lines, size, lvl)}}
        if session:
            _remember(session, lines, size)
        return out
    if lvl == "ok" or not _remember_if_grew(session, lines, size):
        return None  # nudge once per growth, not on every Stop
    return {"systemMessage": message(lines, size, lvl)}


def _flag_value(argv):
    """The value after --memory-dir, or None when absent or when the next item is a flag."""
    pos = argv.index("--memory-dir") + 1
    if pos < len(argv) and not argv[pos].startswith("--"):
        return argv[pos]
    return None


def probe(argv):
    flag = _flag_value(argv) if "--memory-dir" in argv else None
    if "--memory-dir" in argv and flag is None:
        print("usage: memory-budget.py --probe [--memory-dir DIR] [--json]", file=sys.stderr)
        return 2
    mdir, source, lines, size, lvl = resolve({}, flag)
    found = lvl is not None
    if "--json" in argv:
        print(json.dumps({"dir": mdir if found else None, "source": source,
                          "lines": lines, "bytes": size, "level": lvl}))
    else:
        print("memory-budget: dir=%s source=%s lines=%d bytes=%d level=%s" % (
            mdir if found else "NOT FOUND", source, lines, size, lvl or "unknown"))
    if not found:
        print("hint: set CK_MEMORY_DIR to the folder holding MEMORY.md", file=sys.stderr)
        return 3
    return 0


def main(argv):
    if "--probe" in argv:
        return probe(argv)
    try:
        if (os.environ.get("CK_MEMORY_BUDGET") or "").strip().lower() == "off":
            return 0
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
        if not isinstance(payload, dict):
            return 0
        if "--event" in argv:
            event = argv[argv.index("--event") + 1]
        else:
            event = payload.get("hook_event_name")
        if event not in ("SessionStart", "Stop"):
            return 0
        out = hook(event, payload)
        if out:
            print(json.dumps(out))
    except Exception:
        return 0
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception:
        sys.exit(0)
