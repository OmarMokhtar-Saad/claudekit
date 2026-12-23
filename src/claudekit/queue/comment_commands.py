"""PR comment commands: an allow-listed `/queue retry|drop|pause` comment becomes a grant (D-003).

A speed bump, like the typed `/queue` prompt: only logins in ``github_owner_logins`` count, and the
grant record is the one ``grants``/``grant_prompt`` already define. ``retry`` is the owner's
"approve" (it releases an owner item); there is no separate retry grant verb. It does not release a
``protected_paths`` hold: an agent on the owner's ``gh`` login can comment, so that needs a typed
`/queue approve`.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Optional, Protocol, Sequence, Tuple

from claudekit.queue import grant_prompt, grants
from claudekit.queue.forge_gh import decode_pages

_CMD = re.compile(r"/queue\s+(retry|drop|pause)(?:\s+#?([1-9][0-9]{0,8}))?")
_GRANT_VERB = {"retry": "approve", "drop": "drop", "pause": "pause"}


class Api(Protocol):
    def call(self, args: Sequence[str], read: bool = False) -> str: ...


def parse_comment(body: str, pr: int) -> Optional[Tuple[grant_prompt.Command, str]]:
    """The grant command and its canonical prompt text, or None (not ours / wrong PR)."""
    lines = body.strip().splitlines()
    match = _CMD.fullmatch(lines[0].strip()) if lines else None
    if match is None:
        return None
    verb, named = match.group(1), match.group(2)
    if named is not None and (verb == "pause" or int(named) != pr):
        return None
    text = f"/queue {_GRANT_VERB[verb]}" + ("" if verb == "pause" else f" {pr}")
    cmd = grant_prompt.parse(text)
    return (cmd, text) if cmd is not None else None


def login_of(comment: dict) -> str:
    user = comment.get("user")
    login = user.get("login") if isinstance(user, dict) else None
    return login if isinstance(login, str) else ""


def poll(api: Api, slug: str, repo: str, pr: int, cursor: Optional[int], owners: Sequence[str],
         drop: Callable[[dict], Any], log: Callable[[str], None],
         commit: Callable[[int], None] = lambda cursor: None) -> Optional[int]:
    """Act on new allow-listed comments of one PR; return the new ``last_comment_id`` cursor.

    No allow-list = the comments are never read. ``cursor=None`` is first sight of the PR: the
    cursor jumps to the newest comment and nothing is acted on (old commands never replay).
    ``drop`` hands a grant payload to the inbox; an OSError from it stops the scan so the comment
    is retried next dispatch. ``commit`` gets the cursor right after each delivered command.
    """
    if not owners:
        return cursor
    allowed = {name.casefold() for name in owners}
    text = api.call(["api", "--paginate", f"repos/{slug}/issues/{pr}/comments"], read=True)
    comments = [c for page in decode_pages(text) if isinstance(page, list)
                for c in page if isinstance(c, dict) and isinstance(c.get("id"), int)]
    if cursor is None:
        return max((c["id"] for c in comments), default=0)
    for comment in sorted(comments, key=lambda c: c["id"]):
        cid = comment["id"]
        if cid <= cursor:
            continue
        body = comment.get("body")
        url = str(comment.get("html_url", f"comment {cid}"))
        if isinstance(body, str) and body.lstrip().startswith("/queue"):
            try:
                _act(comment, repo, pr, allowed, drop, log, url)
            except OSError as exc:
                log(f"comment command not delivered ({type(exc).__name__}); retry next dispatch")
                break
            commit(cid)
        cursor = cid
    return cursor


def _act(comment: dict, repo: str, pr: int, allowed: set, drop: Callable[[dict], Any],
         log: Callable[[str], None], url: str) -> None:
    login = login_of(comment)
    parsed = parse_comment(comment["body"], pr) if login.casefold() in allowed else None
    if parsed is None:
        log(f"comment command ignored (login or verb not allowed): {url}")
        return
    cmd, text = parsed
    session_id = f"{grants.COMMENT_SESSION_PREFIX}{comment['id']}"
    payload = grant_prompt.build_payload(cmd, repo, session_id, None, text)
    try:
        drop(grants.validate(payload))
    except ValueError as exc:
        log(f"comment command rejected ({exc}): {url}")
        return
    log(f"comment command {cmd.verb} pr={pr} by {login}: {url}")
