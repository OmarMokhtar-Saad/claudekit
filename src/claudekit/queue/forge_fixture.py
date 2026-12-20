"""Forge adapter over ``<root>/.facts.json`` (dry-run and tests). No network, no gh."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

from claudekit.queue.dispatch_ports import ForgeError, PrFacts

FACTS_NAME = ".facts.json"  # dot-name: Store.repos() must never list it


def _one(item: Dict[str, Any]) -> PrFacts:
    try:
        return PrFacts(state=str(item["state"]), draft=bool(item.get("draft", False)),
                       fork=bool(item.get("fork", False)), author=str(item["author"]),
                       head_sha=str(item["head_sha"]), base=str(item.get("base", "main")),
                       labels=tuple(str(x) for x in item.get("labels", [])))
    except (KeyError, TypeError) as exc:
        raise ForgeError("bad_fixture") from exc


def read(root: Path) -> Optional[Dict[str, Any]]:
    try:
        data = json.loads((Path(root) / FACTS_NAME).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise ForgeError("bad_fixture") from exc
    if not isinstance(data, dict):
        raise ForgeError("bad_fixture")
    return data


class FixtureForge:
    def __init__(self, raw: Dict[str, Any]) -> None:
        self._prs = raw.get("prs", {})
        if not isinstance(self._prs, dict):
            raise ForgeError("bad_fixture")

    def facts(self, slug: str, prs: Sequence[int]) -> Dict[int, PrFacts]:
        out: Dict[int, PrFacts] = {}
        for pr in prs:
            item = self._prs.get(str(pr))
            if isinstance(item, dict):
                out[pr] = _one(item)
        return out

    def label_actor(self, slug: str, pr: int, label: str) -> Optional[str]:
        item = self._prs.get(str(pr), {})
        actors = item.get("label_actors", {}) if isinstance(item, dict) else {}
        actor = actors.get(label) if isinstance(actors, dict) else None
        return actor if isinstance(actor, str) else None
