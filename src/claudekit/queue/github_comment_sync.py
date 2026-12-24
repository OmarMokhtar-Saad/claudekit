"""The one bot comment per PR: which text it holds now, posted or edited in place (D-003)."""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Dict, Optional, Tuple

from claudekit.queue import eligibility as el
from claudekit.queue.dispatch_holds import OWNER_CODES
from claudekit.queue.dispatch_ports import ForgeError
from claudekit.queue.gh_comment import MARKER, comment_body, entry_body, resolved_body
from claudekit.queue.gh_marker import Api, find_marker
from claudekit.queue.schema_types import Batch, Entry

GONE = ("merged", "cancelled", "removed")


def waived_merged(entry: Entry, batch: Optional[Batch]) -> bool:
    """A landed PR whose comment may still owe the waived or flaky list (digest stops repeats)."""
    return entry.state == "merged" and batch is not None and bool(batch.waived or batch.flaky)


class CommentSync:
    def __init__(self, api: Api) -> None:
        self.api = api
        self.bot = ""  # the bot login, cached in the state file (marker-comment author check)

    def sync(self, slug: str, pr: int, entry: Entry, batch: Optional[Batch],
             st: Dict[str, Any], now: datetime, trunk: str) -> None:
        """Post or edit this PR's comment when its text changed."""
        text = self._text(entry, batch, st, now, trunk)
        if text is None:
            return
        body, digest = text
        if st.get("comment_digest") == digest:
            return
        cid = st.get("comment_id") or self._find_comment(slug, pr)
        if cid and self._patch(slug, cid, body):
            st["comment_id"] = cid
        else:
            out = self.api.call(["api", "-X", "POST", f"repos/{slug}/issues/{pr}/comments",
                                 "-f", f"body={body}"])
            made = first_dict(out).get("id")
            st["comment_id"] = made if isinstance(made, int) else None
            self._learn_bot(first_dict(out))
        st["comment_digest"] = digest

    def _patch(self, slug: str, cid: int, body: str) -> bool:
        """Edit the comment in place; False when it is gone (404), so the caller recreates it."""
        try:
            self.api.call(["api", "-X", "PATCH", f"repos/{slug}/issues/comments/{cid}",
                           "-f", f"body={body}"])
        except ForgeError as exc:
            if exc.reason != "gh_404":
                raise
            return False
        return True

    def _learn_bot(self, created: Dict[str, Any]) -> None:
        """Our own POST response names the bot: free, no extra gh call."""
        user = created.get("user")
        login = user.get("login") if isinstance(user, dict) else None
        if not self.bot and isinstance(login, str):
            self.bot = login

    def _bot_login(self) -> str:
        """The authenticated login, fetched only when a marker comment is searched (then cached)."""
        if not self.bot:
            try:
                login = first_dict(self.api.call(["api", "user"], read=True)).get("login")
            except ForgeError:
                return ""  # an App token has no /user: adopt nothing, post a fresh comment
            self.bot = login if isinstance(login, str) else ""
        return self.bot

    def _find_comment(self, slug: str, pr: int) -> Optional[int]:
        return find_marker(self.api, slug, pr, MARKER, self._bot_login())

    def _text(self, entry: Entry, batch: Optional[Batch], st: Dict[str, Any], now: datetime,
              trunk: str) -> Optional[Tuple[str, str]]:
        """(body, digest) this entry's comment should hold, None to leave it alone."""
        if entry.state not in GONE and entry.batch_id is None:
            # batchless: never the old batch that the caller's fallback found
            if el.reason_code(entry.failure_reason or "") in OWNER_CODES:
                return entry_body(entry, now, trunk)
            if entry.state in ("queued", "ready") and st.get("comment_id"):
                return resolved_body(entry)
        if batch is None or (entry.state in GONE and not waived_merged(entry, batch)):
            return None
        return comment_body(entry, batch, now)


def first_dict(text: str) -> Dict[str, Any]:
    try:
        value = json.loads(text) if text.strip() else {}
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}
