"""An unreachable Pro keeps an oracle run ``running`` up to the cap before it is lost."""

from __future__ import annotations

from datetime import timedelta

from tests.queue_flow.helpers.oracle_rig import entry, make, step
from tests.queue_flow.helpers.outage_rig import CAP, down


def test_oracle_run_waits_through_an_outage(tmp_path):
    rig = make(tmp_path, unreachable_cap_s=CAP)
    step(rig)
    assert entry(rig).state == "running"
    rig.pro.inner.replies["status"] = down
    rig.clock.moment += timedelta(seconds=601)
    step(rig)
    assert (entry(rig).state, entry(rig).tries) == ("running", [])
    rig.clock.moment += timedelta(seconds=CAP - 600)
    step(rig, allow_start=False)
    assert (entry(rig).state, entry(rig).tries, entry(rig).free_losses) == ("pending", [], 1)
    assert entry(rig).note == "Pro unreachable"
