"""Forge adapter over the ``gh`` CLI. The token lives only in the subprocess env."""
from __future__ import annotations

import json
from typing import Any, Dict, List, Mapping, Optional, Sequence

from claudekit.queue.dispatch_ports import ForgeError, PrFacts, RunEnv

LIST_LIMIT = 200
TIMEOUT_S = 60.0
_FIELDS = "number,isDraft,isCrossRepository,author,headRefOid,baseRefName,labels"
_VIEW_FIELDS = "state," + _FIELDS


def _facts(item: Dict[str, Any], state: str) -> PrFacts:
    try:
        author = item["author"]["login"]
        labels = tuple(str(label["name"]) for label in item["labels"])
        return PrFacts(state=state, draft=bool(item["isDraft"]),
                       fork=bool(item["isCrossRepository"]), author=str(author),
                       head_sha=str(item["headRefOid"]), base=str(item["baseRefName"]),
                       labels=labels)
    except (KeyError, TypeError) as exc:
        raise ForgeError("bad_facts") from exc


def decode_pages(text: str) -> List[Any]:
    """Decode back-to-back JSON documents (``gh api --paginate`` prints one per page)."""
    decoder = json.JSONDecoder()
    out: List[Any] = []
    pos = 0
    while pos < len(text):
        if text[pos].isspace():
            pos += 1
            continue
        try:
            value, pos = decoder.raw_decode(text, pos)
        except ValueError as exc:
            raise ForgeError("bad_json") from exc
        out.append(value)
    return out


class GhForge:
    def __init__(self, run: RunEnv, env: Mapping[str, str]) -> None:
        self._run = run
        self._env = env

    def _gh(self, args: Sequence[str]) -> str:
        res = self._run(["gh", *args], None, TIMEOUT_S, self._env, None)
        if res.returncode != 0:
            raise ForgeError("gh_failed")
        return res.stdout

    def _json(self, args: Sequence[str]) -> Any:
        try:
            return json.loads(self._gh(args))
        except ValueError as exc:
            raise ForgeError("bad_json") from exc

    def facts(self, slug: str, prs: Sequence[int]) -> Dict[int, PrFacts]:
        listed = self._json(["pr", "list", "--repo", slug, "--state", "open",
                             "--limit", str(LIST_LIMIT), "--json", _FIELDS])
        if not isinstance(listed, list):
            raise ForgeError("bad_json")
        if len(listed) >= LIST_LIMIT:
            raise ForgeError("pr_list_truncated")
        open_now: Dict[int, PrFacts] = {}
        for item in listed:
            if isinstance(item, dict) and isinstance(item.get("number"), int):
                open_now[item["number"]] = _facts(item, "open")
        out: Dict[int, PrFacts] = {}
        for pr in prs:
            out[pr] = open_now[pr] if pr in open_now else self._view(slug, pr)
        return out

    def _view(self, slug: str, pr: int) -> PrFacts:
        item = self._json(["pr", "view", str(pr), "--repo", slug, "--json", _VIEW_FIELDS])
        if not isinstance(item, dict) or not isinstance(item.get("state"), str):
            raise ForgeError("bad_json")
        return _facts(item, item["state"].lower())

    def label_actor(self, slug: str, pr: int, label: str) -> Optional[str]:
        text = self._gh(["api", "--paginate", f"repos/{slug}/issues/{pr}/events"])
        best: Optional[tuple] = None
        for page in decode_pages(text):
            if not isinstance(page, list):
                raise ForgeError("bad_json")
            for event in page:
                key = _label_event(event, label)
                if key is not None and (best is None or key[:2] > best[:2]):
                    best = key
        return best[2] if best else None


def _label_event(event: Any, label: str) -> Optional[tuple]:
    if not isinstance(event, dict) or event.get("event") != "labeled":
        return None
    name = event.get("label", {}).get("name") if isinstance(event.get("label"), dict) else None
    if name != label:
        return None
    actor = event.get("actor")
    login = actor.get("login") if isinstance(actor, dict) else None
    if not isinstance(login, str):
        raise ForgeError("bad_json")
    return (str(event.get("created_at", "")), int(event.get("id", 0) or 0), login)
