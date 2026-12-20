"""The I/O shell of the UserPromptSubmit hook: record a typed grant, inject new queue events."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, List, Mapping, Optional

from claudekit.queue import checks, config, events_inject, grant_prompt, grant_send, workid
from claudekit.queue.sessions import SESSION_ID_RE, SessionRecord, SessionStore
from claudekit.queue.store import Store, StoreError

REASON_CAP = 200


@dataclass(frozen=True)
class Result:
    output: dict
    commit: Callable[[], None]


def _noop() -> None:
    return None


def _grant_message(cmd: grant_prompt.Command, repo: Optional[str],
                   send: Callable[[str], str]) -> str:
    """Send the grant for `repo`; the owner-facing line says recorded or why not."""
    verb = cmd.verb + (f" #{cmd.pr}" if cmd.pr is not None else "")
    if repo is None:
        return "queue: grant not recorded: no repo for this session"
    try:
        send(repo)
    except (grant_send.SendError, ValueError, config.ConfigError) as exc:
        return f"queue: {verb} NOT recorded: {checks.clean_text(str(exc), REASON_CAP)}"
    return f"queue: {verb} recorded for {repo}"


def _grant(cmd: grant_prompt.Command, prompt: str, session_id: str, cwd: str,
           rec: Optional[SessionRecord], cfg_path: Optional[Path], clock: Callable[[], datetime],
           uuid_factory: Callable[[], Any], git_remote: Callable[[Path], Optional[str]],
           run: Any) -> str:
    repo = rec.repo if rec else workid.repo_name(Path(cwd), git_remote) if cwd else None

    def send(target: str) -> str:
        cfg = config.load(cfg_path)
        payload = grant_prompt.build_payload(cmd, target, session_id,
                                             rec.work_id if rec else None, prompt)
        sender = grant_send.make_sender(cfg, run, clock, uuid_factory)
        return grant_send.submit(cfg, payload, sender)

    return _grant_message(cmd, repo, send)


def _events(rec: SessionRecord, cfg: config.Config, clock: Callable[[], datetime]):
    """(items, followed, after) for this session, or None when the queue cannot be read."""
    try:
        queue = Store(cfg.read_dir(), clock).load(rec.repo)
    except (StoreError, OSError):
        return None
    after = events_inject.clamp_cursor(rec.last_event_id, queue)
    items = events_inject.new_events(queue, rec.work_id, after)
    followed = rec.followed_by is not None and rec.followed_by != rec.followed_seen
    return items, followed, after


def run(payload: dict, env: Mapping[str, str], clock: Callable[[], datetime],
        uuid_factory: Callable[[], Any], git_remote: Callable[[Path], Optional[str]],
        local_root: Path, config_path: Optional[Path], run: Any) -> Optional[Result]:
    session_id = payload.get("session_id")
    if not isinstance(session_id, str) or SESSION_ID_RE.fullmatch(session_id) is None:
        return None
    store = SessionStore(local_root, clock)
    rec = store.load(session_id)
    lines: List[str] = []
    prompt = payload.get("prompt")
    cmd = grant_prompt.parse(prompt)
    if cmd is not None and isinstance(prompt, str):
        cwd = payload.get("cwd") or env.get("CLAUDE_PROJECT_DIR") or ""
        lines.append(_grant(cmd, prompt, session_id, str(cwd), rec, config_path, clock,
                            uuid_factory, git_remote, run))
    commit = _noop
    if rec is not None:
        found = _events_for(rec, config_path, clock)
        if found is not None:
            items, followed, after = found
            text = events_inject.render(items, followed)
            if text:
                lines.append(text)
                newest = max([after] + [event.id for _entry, event in items])
                commit = _committer(store, session_id, newest, rec.followed_by)
    if not lines:
        return None
    output = {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                     "additionalContext": "\n".join(lines)}}
    return Result(output, commit)


def _events_for(rec: SessionRecord, config_path: Optional[Path], clock: Callable[[], datetime]):
    try:
        cfg = config.load(config_path)
    except config.ConfigError:
        return None
    return _events(rec, cfg, clock)


def _committer(store: SessionStore, session_id: str, newest: int,
               followed_by: Optional[str]) -> Callable[[], None]:
    def commit() -> None:
        store.update_fields(session_id, last_event_id=newest, followed_seen=followed_by)

    return commit
