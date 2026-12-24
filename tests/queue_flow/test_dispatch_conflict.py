"""The tick's merge probe: a proven conflict fails the entry before it reaches a batch."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

import pytest

from claudekit.queue import batch as bt
from tests.queue_flow.helpers.dispatch_fakes import Rig
from tests.queue_flow.helpers.fakes import make_entry

HEAD, TRUNK = "a" * 40, "c" * 40
AT = "2026-12-20T10:00:00Z"


def _rig(tmp_path: Path, probe: Optional[bool], **entry: Any) -> Rig:
    rig = Rig(tmp_path, [make_entry(pr=1, head_sha=HEAD, **entry)])
    rig.pause()
    rig.git.merge_results[HEAD] = probe
    return rig


def _notes(entry: Any) -> list:
    return [event.note for event in entry.events]


def test_queued_conflict_fails_before_batching(tmp_path: Path) -> None:
    rig = _rig(tmp_path, False, state="queued")
    rig.tick()
    entry = rig.queue().entries[0]
    assert (entry.state, entry.failure_reason) == ("failed", "conflict")
    assert "rebase needed" in _notes(entry)
    assert bt.NEEDS_OWNER in entry.labels
    assert rig.git.merge_checks == [(TRUNK, HEAD)]


@pytest.mark.parametrize("probe", [True, None])
def test_clean_or_unknown_probe_promotes(tmp_path: Path, probe: Optional[bool]) -> None:
    rig = _rig(tmp_path, probe, state="queued")
    rig.tick()
    assert rig.queue().entries[0].state == "ready"
    assert rig.git.merge_checks == [(TRUNK, HEAD)]


def test_ready_without_recheck_is_not_probed(tmp_path: Path) -> None:
    rig = _rig(tmp_path, False, state="ready", ready_at=AT)
    rig.tick()
    assert rig.queue().entries[0].state == "ready"
    assert rig.git.merge_checks == []


def test_ready_recheck_conflict_fails_without_requeue(tmp_path: Path) -> None:
    rig = _rig(tmp_path, False, state="ready", ready_at=AT, recheck=True)
    rig.tick()
    entry = rig.queue().entries[0]
    assert (entry.state, entry.failure_reason, entry.ready_at) == ("failed", "conflict", None)
    assert not [n for n in _notes(entry) if n.startswith("back to queued")]


def test_batched_entry_is_left_to_staging(tmp_path: Path) -> None:
    rig = _rig(tmp_path, False, state="ready", ready_at=AT, recheck=True, batch_id="b1")
    rig.tick()
    assert rig.queue().entries[0].state == "ready"
    assert rig.git.merge_checks == []


def test_staging_conflict_leaves_no_batch(tmp_path: Path) -> None:
    rig = _rig(tmp_path, True, state="ready", ready_at=AT, batch_id="b1")
    with rig.store.transaction("demo") as queue:
        bt.apply_conflicts(queue, [1], rig.clock.moment)
    assert rig.queue().entries[0].batch_id is None
