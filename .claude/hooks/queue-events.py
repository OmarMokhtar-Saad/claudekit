#!/usr/bin/env python3
"""UserPromptSubmit hook: record the owner's typed /queue grant and show new queue events.

Advisory, never a gate: any error is logged to hooks.log and the hook still exits 0.
"""
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

HOOK_NAME = "queue-events"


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
        from claudekit.cli.queue import ship
        from claudekit.queue import events_run, session_start, sessions
    finally:
        if src in sys.path:
            sys.path.remove(src)
    return events_run, sessions, session_start, ship


def main():
    if os.environ.get("ECC_HOOK_PROFILE") == "minimal":
        return 0
    try:
        try:
            payload = json.loads(sys.stdin.read() or "")
        except ValueError:  # silent-ok: not JSON is not our input; an advisory hook stays quiet
            return 0
        if not isinstance(payload, dict):
            return 0
        events_run, sessions, session_start, ship = _load_modules()
        res = events_run.run(
            payload, os.environ, _utc_now, lambda: uuid.uuid4().hex,
            lambda cwd: session_start.default_git_remote(
                cwd, timeout_s=session_start.PROMPT_GIT_REMOTE_TIMEOUT_S), local_root=sessions.default_root(),
            config_path=None, run=ship.real_run)
        if res is not None:
            sys.stdout.write(json.dumps(res.output))
            sys.stdout.flush()
            res.commit()
    except Exception as exc:
        hlog("ERROR", type(exc).__name__ + ": " + str(exc)[:200])
    return 0


if __name__ == "__main__":
    sys.exit(main())
