"""A Pro that sleeps mid-suite: suspended time is not suite time, a non-green run is untrusted."""
from __future__ import annotations

import dataclasses

from queue_flow.helpers.suite_rig import GREEN, rig_for, run

RED = "1 failed in 1.00s\nFAILED tests/a.py::t\n"
RUNNING = (None,) * 5


def sleeping_run(rig, job, extra=0, jump_on=3):
    """Run with a sleep that advances the clock; returns the result and lease-live records."""
    records = []

    def fake(seconds):
        records.append(rig.lock.read().lease_until > rig.clock.now)
        rig.clock.advance(seconds + extra + (3600 if len(records) == jump_on else 0))

    deps = dataclasses.replace(rig.work_deps(), sleep=fake)
    return run(rig, job, deps=deps), records


def test_a_suspend_does_not_use_the_suite_budget(tmp_path):
    rig, job = rig_for(tmp_path, RUNNING + (0,), logs=[GREEN, GREEN])
    result, _ = sleeping_run(rig, job)
    assert result["exit"] == 0 and result["timed_out"] is False
    assert "suspended" not in result
    assert result["duration_s"] < 60


def test_red_after_a_suspend_is_untrusted(tmp_path):
    rig, job = rig_for(tmp_path, RUNNING + (1,), logs=[RED, GREEN])
    result, _ = sleeping_run(rig, job)
    assert result["exit"] == 125
    assert result["suspended"] is True and result["infra_fault"] is True
    assert result["failed_tests"] == [] and result["timed_out"] is False


def test_the_lease_is_renewed_on_wake(tmp_path):
    rig, job = rig_for(tmp_path, RUNNING + (0,), logs=[GREEN, GREEN])
    _, records = sleeping_run(rig, job)
    assert len(records) >= 4 and records[3]


def test_a_short_stall_still_times_out(tmp_path):
    rig, job = rig_for(tmp_path, RUNNING + (0,), logs=[GREEN, GREEN])
    result, _ = sleeping_run(rig, job, extra=30, jump_on=0)
    assert result["exit"] == 124
    assert "suspended" not in result
