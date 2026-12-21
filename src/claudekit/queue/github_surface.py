"""The queue on GitHub (D-003): ck-queue commit status, needs-owner label, one batch comment.

Called by the dispatcher after each state change. Bot token, ``gh api`` subprocess only. A GitHub
error is logged and retried next dispatch; it never blocks a batch. At most one status and one
comment edit per PR per dispatch (a change is sent once, then remembered in the state file).
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from claudekit.queue import batch as bt
from claudekit.queue import comment_commands
from claudekit.queue.batch import NEEDS_OWNER
from claudekit.queue.dispatch_ports import ForgeError, RunEnv
from claudekit.queue.forge_gh import TIMEOUT_S
from claudekit.queue.gh_marker import find_marker
from claudekit.queue.schema_types import Batch, Entry, Queue

MARKER = "<!-- ck-queue -->"
CONTEXT = "ck-queue"
DESC_CAP = 140
_GONE = ("merged", "cancelled", "removed")
_DONE = _GONE + ("failed",)


class GhApi:
    """``gh api`` over an injected runner. Dry-run: print each planned write, send nothing."""

    def __init__(self, run: RunEnv, env: Mapping[str, str], dry_run: bool = False,
                 say: Callable[[str], None] = print) -> None:
        self._run, self._env, self.dry_run, self._say = run, env, dry_run, say

    def as_dry(self, say: Callable[[str], None]) -> "GhApi":
        return GhApi(self._run, self._env, True, say)

    def call(self, args: Sequence[str], read: bool = False) -> str:
        if self.dry_run:
            if not read:
                self._say("DRY gh " + " ".join(args))
            return ""
        res = self._run(["gh", *args], None, TIMEOUT_S, self._env, None)
        if res.returncode != 0:
            raise ForgeError("gh_404" if "404" in res.stderr else "gh_failed")
        return res.stdout


def _batch_of(queue: Queue, entry: Entry) -> Optional[Batch]:
    if entry.batch_id:
        found = bt.find_batch(queue, entry.batch_id)
        if found is not None:
            return found
    return next((b for b in reversed(queue.batches)
                 if any(m["pr"] == entry.pr for m in b.members)), None)


def desired_status(entry: Entry, batch: Optional[Batch]) -> Optional[Tuple[str, str]]:
    """(state, description) of the ck-queue status for this entry, None when it needs none."""
    if entry.state == "failed":
        test = entry.failed_tests[0] if entry.failed_tests else entry.failure_reason or "unknown"
        return "failure", f"failed: {test}"[:DESC_CAP]
    if entry.state in _GONE:
        return None
    if entry.batch_id and batch is not None:
        if batch.state in ("would_land", "green", "landed"):
            return "success", f"green in batch {batch.id}"
        return "pending", f"testing in batch {batch.id}"
    pos = f" · position {entry.position}" if entry.position else ""
    return "pending", f"waiting{pos}"


def _minutes(entry: Entry, batch: Batch, now: datetime) -> Optional[int]:
    start = bt.parse_iso(entry.ready_at)
    if start is None:
        return None
    end = bt.parse_iso(batch.finished_at) or now
    return max(0, int((end - start).total_seconds() // 60))


def comment_body(entry: Entry, batch: Batch, now: datetime) -> Tuple[str, str]:
    """(body, digest). The digest skips the minutes line so a ticking clock is not an edit."""
    members = ", ".join(f"#{m['pr']}" for m in batch.members)
    lines = [MARKER, f"**ck-queue** · batch `{batch.id}`", f"- Members: {members}",
             f"- Result: {batch.state}"]
    if entry.failed_tests:
        lines.append(f"- Failing test: `{entry.failed_tests[0]}`")
    digest = hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()
    minutes = _minutes(entry, batch, now)
    if minutes is not None:
        lines.append(f"- Minutes from READY: {minutes}")
    return "\n".join(lines), digest


class GithubSurface:
    def __init__(self, api: GhApi, state_dir: Path, owners: Sequence[str] = (),
                 drop: Optional[Callable[[dict], Any]] = None, status_url: str = "") -> None:
        self.api, self.state_dir, self.owners = api, Path(state_dir), tuple(owners)
        self.drop, self.status_url = drop, status_url
        self._bot = ""  # the bot login, cached in the state file (marker-comment author check)

    # state file: {"bot_login": str, "prs": {"<pr>": {...}}}
    def _load(self, repo: str) -> Dict[str, Any]:
        try:
            data = json.loads((self.state_dir / f"{repo}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        if not isinstance(data, dict) or not isinstance(data.get("prs"), dict):
            data = {"prs": {}}
        return data

    def _save(self, repo: str, data: Dict[str, Any]) -> None:
        if self.api.dry_run:
            return
        self.state_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.state_dir / f".{repo}.json.tmp"
        tmp.write_text(json.dumps(data, sort_keys=True), encoding="utf-8")
        os.replace(tmp, self.state_dir / f"{repo}.json")

    def step(self, repo: str, slug: str, queue: Queue, now: datetime,
             log: Callable[[str], None]) -> None:
        """Poll comment commands, then sync status, label and comment. Never raises on GitHub."""
        data = self._load(repo)
        self._bot = str(data.get("bot_login") or "")
        try:
            self._each_pr(repo, slug, queue, now, log, data)
        finally:  # a later PR's exception must not lose a cursor already moved past a dropped grant
            self._persist(repo, data, log)

    def _each_pr(self, repo: str, slug: str, queue: Queue, now: datetime,
                 log: Callable[[str], None], data: Dict[str, Any]) -> None:
        for entry in queue.entries:
            if entry.state in _GONE and not data["prs"].get(str(entry.pr), {}).get("label"):
                continue
            st = data["prs"].setdefault(str(entry.pr), {})
            halted = self._commands(repo, slug, entry, st, log,
                                    lambda: self._persist(repo, data, log))
            if halted or self._sync(slug, queue, entry, st, now, log):
                log("github step stopped for this dispatch after a gh failure")
                return

    def _persist(self, repo: str, data: Dict[str, Any], log: Callable[[str], None]) -> None:
        if self._bot:
            data["bot_login"] = self._bot
        try:
            self._save(repo, data)
        except OSError as exc:
            log(f"github state not saved: {type(exc).__name__}")

    def plan(self, repo: str, slug: str, queue: Queue, now: datetime) -> List[str]:
        """Dry-run: the calls a dispatch would make, collected and not sent."""
        out: List[str] = []
        probe = GithubSurface(self.api.as_dry(out.append), self.state_dir, (), None,
                              self.status_url)
        probe.step(repo, slug, queue, now, out.append)
        return out

    def _commands(self, repo: str, slug: str, entry: Entry, st: Dict[str, Any],
                  log: Callable[[str], None], persist: Callable[[], None]) -> bool:
        """Poll one PR's comments. True = a non-404 gh failure: stop GitHub for this dispatch."""
        if not self.owners or self.drop is None or entry.state in _DONE:
            return False

        def commit(cursor: int) -> None:
            st["last_comment_id"] = cursor
            persist()

        seen = st.get("last_comment_id")
        try:
            st["last_comment_id"] = comment_commands.poll(
                self.api, slug, repo, entry.pr, None if seen is None else int(seen), self.owners,
                self.drop, log, commit)
        except ForgeError as exc:
            log(f"github comments #{entry.pr}: {exc.reason}")
            return exc.reason != "gh_404"
        return False

    def _sync(self, slug: str, queue: Queue, entry: Entry, st: Dict[str, Any], now: datetime,
              log: Callable[[str], None]) -> bool:
        """Status, label, comment. True = a non-404 gh failure: stop GitHub for this dispatch."""
        batch = _batch_of(queue, entry)
        for name, step in (("status", lambda: self._status(slug, entry, batch, st)),
                           ("label", lambda: self._label(slug, entry, st)),
                           ("comment", lambda: self._comment(slug, entry, batch, st, now))):
            try:
                step()
            except ForgeError as exc:
                log(f"github {name} #{entry.pr}: {exc.reason}; retry next dispatch")
                if exc.reason != "gh_404":
                    return True
        return False

    def _status(self, slug: str, entry: Entry, batch: Optional[Batch], st: Dict[str, Any]) -> None:
        want = desired_status(entry, batch)
        key = f"{entry.head_sha}|{want}"
        if want is None or st.get("status") == key:
            return
        args = ["api", "-X", "POST", f"repos/{slug}/statuses/{entry.head_sha}",
                "-f", f"state={want[0]}", "-f", f"context={CONTEXT}", "-f", f"description={want[1]}"]
        if self.status_url:
            args += ["-f", f"target_url={self.status_url}"]
        self.api.call(args)
        st["status"] = key

    def _label(self, slug: str, entry: Entry, st: Dict[str, Any]) -> None:
        want = NEEDS_OWNER in entry.labels and entry.state not in _DONE
        if want == bool(st.get("label")):
            return
        issue = f"repos/{slug}/issues/{entry.pr}/labels"
        if want:
            self._ensure_label(slug)
            self.api.call(["api", "-X", "POST", issue, "-f", f"labels[]={NEEDS_OWNER}"])
        else:
            try:
                self.api.call(["api", "-X", "DELETE", f"{issue}/{NEEDS_OWNER}"])
            except ForgeError as exc:
                if exc.reason != "gh_404":  # already gone is fine
                    raise
        st["label"] = want

    def _ensure_label(self, slug: str) -> None:
        marker = self.state_dir / f".label-{slug.replace('/', '_')}"
        if marker.exists():
            return
        try:
            self.api.call(["api", f"repos/{slug}/labels/{NEEDS_OWNER}"], read=True)
        except ForgeError:
            self.api.call(["api", "-X", "POST", f"repos/{slug}/labels", "-f",
                           f"name={NEEDS_OWNER}", "-f", "color=d93f0b", "-f",
                           "description=Waiting for the owner (ck queue)"])
        if not self.api.dry_run:
            self.state_dir.mkdir(parents=True, exist_ok=True)
            marker.write_text("1", encoding="utf-8")

    def _comment(self, slug: str, entry: Entry, batch: Optional[Batch], st: Dict[str, Any],
                 now: datetime) -> None:
        if batch is None or entry.state in _GONE:
            return
        body, digest = comment_body(entry, batch, now)
        if st.get("comment_digest") == digest:
            return
        cid = st.get("comment_id") or self._find_comment(slug, entry.pr)
        if cid and self._patch(slug, cid, body):
            st["comment_id"] = cid
        else:
            out = self.api.call(["api", "-X", "POST", f"repos/{slug}/issues/{entry.pr}/comments",
                                 "-f", f"body={body}"])
            made = _first_dict(out).get("id")
            st["comment_id"] = made if isinstance(made, int) else None
            self._learn_bot(_first_dict(out))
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
        if not self._bot and isinstance(login, str):
            self._bot = login

    def _bot_login(self) -> str:
        """The authenticated login, fetched only when a marker comment is searched (then cached)."""
        if not self._bot:
            try:
                login = _first_dict(self.api.call(["api", "user"], read=True)).get("login")
            except ForgeError:
                return ""  # an App token has no /user: adopt nothing, post a fresh comment
            self._bot = login if isinstance(login, str) else ""
        return self._bot

    def _find_comment(self, slug: str, pr: int) -> Optional[int]:
        return find_marker(self.api, slug, pr, MARKER, self._bot_login())


def _first_dict(text: str) -> Dict[str, Any]:
    try:
        value = json.loads(text) if text.strip() else {}
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}
