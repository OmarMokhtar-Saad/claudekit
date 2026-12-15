#!/usr/bin/env python3
"""session-model.py - SessionStart (ledger): record which model this session runs on.

delegate-nudge.py enforces delegation only on the top two capability tiers, so it has to know
the session model before the transcript does. Claude Code's SessionStart payload carries no
model, and a headless session writes no assistant line until its first tool call is under
way (both probed on 2.1.280). So the model is resolved here, in order:

  1. `--model X` / `--model=X` on the claude process (`CLAUDE_PID`; argv from /proc, then
     macOS KERN_PROCARGS2 (exact elements), then `ps -ww` (whitespace split: a single quoted
     argument such as "--model x" can then read as a flag; only used when sysctl is refused));
  2. ANTHROPIC_MODEL;
  3. `"model"` in .claude/settings.local.json, .claude/settings.json, ~/.claude/settings.json.

and written to .claude/runtime/session-model/<session>.json as {"model", "source"}. No
answer writes {"model": null}: the nudge then stays advisory. A later /model switch is
picked up by the nudge from the transcript itself.

Ledger tier: exit 0 always, nothing on stdout or stderr. stdlib only, py3.9.
"""

import json
import os
import subprocess
import sys


def _args_from_proc(pid):
    """argv from /proc/<pid>/cmdline (Linux): exact, NUL-separated, no ps needed."""
    try:
        with open("/proc/%s/cmdline" % pid, "rb") as fh:
            raw = fh.read()
    except Exception:
        return []
    return [a for a in raw.decode("utf-8", "replace").split("\0") if a]


def _parse_procargs2(raw):
    """argv from a KERN_PROCARGS2 buffer: argc, exec path, NUL padding, then argc strings."""
    try:
        argc = int.from_bytes(raw[:4], sys.byteorder)
        rest = raw[4:]
        end = rest.index(b"\0")
        rest = rest[end:].lstrip(b"\0")
        parts = rest.split(b"\0")
        if argc < 1 or len(parts) < argc:
            return []
        return [a.decode("utf-8", "replace") for a in parts[:argc]]
    except Exception:
        return []


def _args_from_procargs2(pid):
    """argv via sysctl KERN_PROCARGS2 (macOS, same-uid processes); [] on any failure."""
    if sys.platform != "darwin":
        return []
    try:
        import ctypes
        import ctypes.util
        libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
        mib = (ctypes.c_int * 3)(1, 49, int(pid))
        size = ctypes.c_size_t(0)
        if libc.sysctl(mib, 3, None, ctypes.byref(size), None, 0) != 0:
            return []
        buf = ctypes.create_string_buffer(size.value)
        if libc.sysctl(mib, 3, buf, ctypes.byref(size), None, 0) != 0:
            return []
        return _parse_procargs2(buf.raw[:size.value])
    except Exception:
        return []


def _args_from_ps(pid):
    """argv from `ps -ww` (macOS and anywhere /proc is absent); -ww stops width truncation."""
    try:
        return subprocess.run(["ps", "-ww", "-o", "args=", "-p", str(pid)], capture_output=True,
                              text=True, timeout=5).stdout.split()
    except Exception:
        return []


def _from_argv(pid):
    if not str(pid or "").isdigit():
        return None
    args = _args_from_proc(pid) or _args_from_procargs2(pid) or _args_from_ps(pid)
    for i, arg in enumerate(args):
        if arg == "--model" and i + 1 < len(args):
            return args[i + 1]
        if arg.startswith("--model="):
            return arg.split("=", 1)[1] or None
    return None


def _from_settings(root):
    home = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    for path in (os.path.join(root, ".claude", "settings.local.json"),
                 os.path.join(root, ".claude", "settings.json"),
                 os.path.join(home, "settings.json")):
        try:
            with open(path, encoding="utf-8") as fh:
                model = json.load(fh).get("model")
        except Exception:
            continue
        if isinstance(model, str) and model:
            return model
    return None


def resolve(root):
    model = _from_argv(os.environ.get("CLAUDE_PID"))
    if model:
        return model, "argv"
    if os.environ.get("ANTHROPIC_MODEL"):
        return os.environ["ANTHROPIC_MODEL"], "env"
    model = _from_settings(root)
    return (model, "settings") if model else (None, "unknown")


def ledger_path(root, session_id):
    safe = "".join(ch for ch in str(session_id or "") if ch.isalnum() or ch in "-_")[:64]
    return os.path.join(root, ".claude", "runtime", "session-model", (safe or "unknown") + ".json")


def main():
    try:
        payload = json.load(sys.stdin)
        root = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
        model, source = resolve(root)
        path = ledger_path(root, payload.get("session_id"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"model": model, "source": source}, fh)
    except Exception:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
