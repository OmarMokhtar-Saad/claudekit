#!/usr/bin/env python3
"""SessionStart hook: give the session a work id and a title, and claim an adopt file.

Advisory, never a gate: any error is logged to hooks.log and the hook still exits 0.
"""
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

HOOK_NAME = "queue-session"


def hlog(level: str, message: str) -> None:
    """Append one line to hooks.log. Never raises."""
    try:
        root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
        log = Path(os.environ.get("LOG_FILE") or root / ".claude" / "hooks" / "hooks.log")
        log.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with log.open("a", encoding="utf-8") as fh:
            fh.write("[%s] [%s] %s: %s\n" % (stamp, level, HOOK_NAME, message))
    except OSError:  # silent-ok: an advisory hook must not fail on an unwritable log
        pass


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _load_modules():
    root = Path(__file__).resolve().parents[2]
    src = str(root / "src")
    sys.path.insert(0, src)
    try:
        from claudekit.queue import session_start, sessions
    finally:
        if src in sys.path:
            sys.path.remove(src)
    return session_start, sessions


def main():
    if os.environ.get("ECC_HOOK_PROFILE") == "minimal":
        return 0
    try:
        payload = json.loads(sys.stdin.read() or "")
        if not isinstance(payload, dict):
            return 0
        session_start, sessions = _load_modules()
        result = session_start.run(
            payload, os.environ, _utc_now, session_start.default_rand,
            lambda cwd: session_start.default_git_remote(cwd, lambda msg: hlog("WARN", msg)),
            local_root=sessions.default_root(), config_path=None)
        if result is not None:
            print(json.dumps(result))
    except Exception as exc:
        hlog("ERROR", type(exc).__name__ + ": " + str(exc)[:200])
    return 0


if __name__ == "__main__":
    sys.exit(main())
