"""``needs-owner`` on not-eligible holds: set by the dispatcher, released on promote and requeue."""
from __future__ import annotations

import pytest

from claudekit.queue import alerts, dispatch_holds
from claudekit.queue.batch import NEEDS_OWNER, apply_conflicts
from claudekit.queue.bisect_apply import RED_CAP
from claudekit.queue.checks import iso_utc
from claudekit.queue.dispatch_ports import DiffInfo
from claudekit.queue.handlers import enqueue
from claudekit.queue.schema_types import Batch
from tests.queue_flow.helpers.dispatch_fakes import Rig, facts
from tests.queue_flow.helpers.fakes import NOW, enqueue_payload, make_entry

A, B = "a" * 40, "b" * 40


def rig_with(tmp_path, **entry):
    rig = Rig(tmp_path, [make_entry(head_sha=A, **entry)])
    rig.pause()
    return rig


def held(tmp_path):
    rig = rig_with(tmp_path)
    rig.git.diffs[A] = DiffInfo(paths=(".claude/settings.json",), files=1)
    rig.tick()
    return rig


def push_clean_head(rig):
    with rig.store.transaction("demo") as queue:
        enqueue(queue, enqueue_payload(1, sha=B), NOW)
    rig.forge.by_pr[1] = facts(head_sha=B)
    rig.git.heads[1] = B
    rig.tick(60)
    return rig.queue().entries[0]


def test_hold_sets_label_and_one_event(tmp_path):
    rig = held(tmp_path)
    rig.tick(60)
    entry = rig.queue().entries[0]
    assert (entry.state, entry.failure_reason) == ("queued", "protected_paths")
    assert entry.labels == [NEEDS_OWNER]
    assert len([e for e in entry.events if e.note.startswith("not eligible")]) == 1


def test_hold_then_pass_releases_label_and_alerts_once_more(tmp_path):
    rig = held(tmp_path)
    entry = push_clean_head(rig)
    assert (entry.state, entry.failure_reason, entry.labels) == ("ready", None, [])
    with rig.store.transaction("demo") as queue:
        queue.batches.append(Batch(id="b-1", base_sha="c" * 40, staging_sha="d" * 40,
                                   members=[{"pr": 1, "head_sha": B}], state="would_land",
                                   nonce="0" * 32, started_at=iso_utc(NOW), worktree=""))
        queue.entries[0].batch_id = "b-1"
        assert alerts.ready_for_merge(queue, NOW, landable=False) == 1
        assert queue.entries[0].labels == [NEEDS_OWNER]


def test_bisect_cap_label_survives_promote_and_requeue(tmp_path):
    rig = rig_with(tmp_path, failure_reason="suite_red", attempts=1, labels=[NEEDS_OWNER])
    rig.tick()
    entry = rig.queue().entries[0]
    assert (entry.state, entry.labels) == ("ready", [NEEDS_OWNER])
    with rig.store.transaction("demo") as queue:
        queue.entries[0].state, queue.entries[0].failure_reason = "failed", "suite_red"
        enqueue(queue, enqueue_payload(1, sha=B), NOW)
        assert queue.entries[0].labels == [NEEDS_OWNER]


def test_cap_label_kept_after_a_conflict_overwrote_the_code(tmp_path):
    rig = rig_with(tmp_path, attempts=RED_CAP, failure_reason="suite_red", labels=[NEEDS_OWNER])
    with rig.store.transaction("demo") as queue:
        apply_conflicts(queue, [1], NOW)
        enqueue(queue, enqueue_payload(1, sha=B), NOW)
        assert queue.entries[0].labels == [NEEDS_OWNER]


@pytest.mark.parametrize("case", [{"draft": True}, {"fork": True}, {"base": "other"}])
def test_hold_is_reached_only_for_heavy_reasons(tmp_path, monkeypatch, case):
    calls = []
    monkeypatch.setattr(dispatch_holds, "hold", lambda *args: calls.append(args))
    rig = rig_with(tmp_path)
    rig.forge.by_pr[1] = facts(**case)
    rig.tick()
    entry = rig.queue().entries[0]
    assert (calls, entry.state, entry.labels) == ([], "queued", [])
