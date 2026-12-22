"""Simulate a Pro outage on the dispatcher ``Rig``: raising replies, then back online."""

from __future__ import annotations

from typing import Any

from claudekit.queue.pro_client import ProUnreachable
from tests.queue_flow.helpers.dispatch_fakes import Rig
from tests.queue_flow.helpers.fakes import make_entry

STAGING = "d" * 40
CAP = 600 + 3750  # unreachable cap: default heartbeat_s plus the suite timeout
VERBS = ("start", "status", "cancel")


def down(*_a: Any) -> Any:
    raise ProUnreachable("ssh_failed")


def offline(rig: Rig, *verbs: str) -> None:
    for verb in verbs or VERBS:
        rig.pro.replies[verb] = down


def online(rig: Rig) -> None:
    for verb in [v for v, reply in rig.pro.replies.items() if reply is down]:
        rig.pro.replies.pop(verb)


def suite(rig: Rig, state: str, **result: Any) -> None:
    """A ``status`` answer for the newest batch: our nonce, no lock."""

    def build(batch_id: str, _nonce: Any) -> Any:
        batch = rig.queue().batches[-1]
        body = {"state": state, "nonce": batch.nonce, "sha": STAGING, "result": result or None}
        return {"ok": True, "kind": "ok", "verb": "status", "suite": body, "lock": None}

    rig.pro.replies["status"] = build


def ready(pr: int = 1, **kw: Any) -> Any:
    fields: Any = dict(pr=pr, state="ready", ready_at="2026-12-20T11:00:00Z")
    fields.update(kw)
    return make_entry(**fields)
