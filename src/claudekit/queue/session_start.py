"""The I/O shell of the SessionStart hook: work id, session file, adopt claim, session title."""
from __future__ import annotations

import secrets
import subprocess
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Callable, Mapping, Optional

from claudekit.queue import checks, config, workid
from claudekit.queue.schema_types import TERMINAL
from claudekit.queue.sessions import SESSION_ID_RE, SessionRecord, SessionStore
from claudekit.queue.store import Store, StoreError

# Below the 10 s harness timeout of the hook entry: at 10 s the hook is killed before it can log.
GIT_REMOTE_TIMEOUT_S = 8
# Prompt-time hooks run on every message: keep their git lookup short.
PROMPT_GIT_REMOTE_TIMEOUT_S = 2


def default_rand() -> str:
    return secrets.token_hex(3)


def default_git_remote(cwd: Path, log: Optional[Callable[[str], None]] = None,
                       run: Optional[Callable] = None,
                       timeout_s: float = GIT_REMOTE_TIMEOUT_S) -> Optional[str]:
    try:
        done = (run or subprocess.run)(
            ["git", "-C", str(cwd), "config", "--get", "remote.origin.url"],
            capture_output=True, text=True, timeout=timeout_s, check=False)
    except subprocess.TimeoutExpired:
        if log is not None:
            log("session title skipped: git config remote.origin.url timed out after "
                "%s s in %s" % (timeout_s, cwd))
        return None
    except (OSError, subprocess.SubprocessError):
        return None
    out = done.stdout.strip()
    return out if done.returncode == 0 and out else None


def _open_pr(cfg: config.Config, repo: str, work_id: str,
             clock: Callable[[], datetime]) -> Optional[int]:
    try:
        queue = Store(cfg.read_dir(), clock).load(repo)
    except (StoreError, OSError):
        return None
    prs = [e.pr for e in queue.entries if e.work_id == work_id and e.state not in TERMINAL]
    return max(prs) if prs else None


def _build_record(existing: Optional[SessionRecord], repo: str, machine: str, work_id: str,
                  title: str, now: datetime) -> SessionRecord:
    if existing is None:
        return SessionRecord(work_id=work_id, repo=repo, machine=machine,
                             started=checks.iso_utc(now), title=title, title_emitted=True)
    return replace(existing, work_id=work_id, repo=repo, machine=machine, title=title,
                   title_emitted=True)


def run(payload: dict, env: Mapping[str, str], clock: Callable[[], datetime],
        rand: Callable[[], str], git_remote: Callable[[Path], Optional[str]],
        local_root: Path, config_path: Optional[Path]) -> Optional[dict]:
    session_id = payload.get("session_id")
    cwd = payload.get("cwd") or env.get("CLAUDE_PROJECT_DIR")
    if not isinstance(session_id, str) or SESSION_ID_RE.fullmatch(session_id) is None:
        return None
    if not isinstance(cwd, str) or not cwd:
        return None
    repo = workid.repo_name(Path(cwd), git_remote)
    if repo is None:
        return None
    cfg = config.load(config_path)
    store = SessionStore(local_root, clock)
    existing = store.load(session_id)
    adopted = store.claim_adopt(cwd)
    now = clock()
    work_id, source = workid.resolve(env, adopted, existing.work_id if existing else None,
                                     now, rand)
    title = workid.format_title(repo, work_id, _open_pr(cfg, repo, work_id, clock))
    emit = existing is None or existing.title != title or not existing.title_emitted
    rec = _build_record(existing, repo, cfg.role, work_id, title, now)
    if existing is None or rec != existing:
        store.upsert(session_id, rec)
    if source == "adopt":
        store.mark_followed(work_id, session_id)
    store.sweep()
    if not emit:
        return None
    return {"hookSpecificOutput": {"hookEventName": "SessionStart", "sessionTitle": title}}
