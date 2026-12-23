"""Is GitHub Actions down? Read from the public status page; doubt counts as down (CI hold)."""
from __future__ import annotations

import json
import urllib.request
from typing import Any, Callable, Optional

STATUS_URL = "https://www.githubstatus.com/api/v2/components.json"
_TIMEOUT_S = 10
_MAX_BYTES = 1_000_000  # the real page is ~4 KB; more is not the status page


def _fetch() -> bytes:
    with urllib.request.urlopen(STATUS_URL, timeout=_TIMEOUT_S) as resp:  # noqa: S310  # nosec B310 (fixed https URL)
        return bytes(resp.read(_MAX_BYTES + 1))


def actions_down(payload: Any) -> bool:
    """True unless the ``Actions`` component is present and ``operational``."""
    comps = payload.get("components") if isinstance(payload, dict) else None
    if not isinstance(comps, list):
        return True
    for comp in comps:
        if isinstance(comp, dict) and comp.get("name") == "Actions":
            return bool(comp.get("status") != "operational")
    return True


def _read(fetch: Callable[[], bytes]) -> bool:
    try:
        raw = fetch()
        if len(raw) > _MAX_BYTES:
            raise ValueError("status page over 1 MB")
        return actions_down(json.loads(raw.decode("utf-8")))
    except Exception as exc:  # any failure to read = hold, never a silent green
        print(f"actions_health: status page unreadable ({type(exc).__name__}); holding CI")
        return True


def probe(fetch: Optional[Callable[[], bytes]] = None) -> Callable[[], bool]:
    """A callable answering "is Actions down?" (True = hold); it reads the page once, then remembers."""
    source = fetch or _fetch
    seen: list = []

    def down() -> bool:
        if not seen:
            seen.append(_read(source))
        return bool(seen[0])

    return down
