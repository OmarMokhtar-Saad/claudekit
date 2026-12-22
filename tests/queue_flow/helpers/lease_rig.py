"""Dispatcher lease rig: ready entries, fake status replies, a started batch."""
from __future__ import annotations

from datetime import timedelta

from claudekit.queue.checks import iso_utc
from tests.queue_flow.helpers.dispatch_fakes import Rig
from tests.queue_flow.helpers.fakes import NOW, make_entry

STAGING = "d" * 40


def ready(pr=1, **kw):
    fields = dict(pr=pr, state="ready", ready_at="2026-12-20T11:00:00Z")
    fields.update(kw)
    return make_entry(**fields)


def reply(rig, state, nonce=None, lock="same", **result):
    """A fake ``status`` answer for the newest batch."""
    def build(batch_id, _nonce):
        if not rig.queue().batches:  # build-gate probe before any batch exists
            return {"ok": True, "kind": "ok", "verb": "status", "suite": None, "lock": None}
        batch = rig.queue().batches[-1]
        suite = {"state": state, "nonce": nonce or batch.nonce, "sha": STAGING,
                 "result": result or None}
        held = None
        if lock == "same":
            held = {"batch_id": batch_id, "lease_until": iso_utc(NOW + timedelta(minutes=5))}
        elif lock:
            held = {"batch_id": batch_id, "lease_until": iso_utc(lock)}
        return {"ok": True, "kind": "ok", "verb": "status", "suite": suite, "lock": held}
    rig.pro.replies["status"] = build


def started(tmp_path, entries=None, **cfg):
    rig = Rig(tmp_path, entries or [ready()], **cfg)
    assert rig.tick().started
    rig.pause()
    return rig
