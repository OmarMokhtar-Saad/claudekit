from __future__ import annotations

from tests.queue_flow.helpers.dispatch_fakes import Rig, facts
from tests.queue_flow.helpers.fakes import make_entry

A, B, C = "a" * 40, "b" * 40, "e" * 40


def queued(pr=1, sha=A):
    return make_entry(pr=pr, head_sha=sha)


def test_promotion_sets_ready_at_once(tmp_path):
    rig = Rig(tmp_path, [queued()])
    rig.pause()
    report = rig.tick()
    entry = rig.queue().entries[0]
    assert report.promoted == [1] and entry.state == "ready" and entry.ready_at
    first = entry.ready_at
    rig.tick(60)
    again = rig.queue().entries[0]
    assert again.ready_at == first
    assert len([e for e in again.events if e.state == "ready"]) == 1


def test_ineligible_stays_queued(tmp_path):
    rig = Rig(tmp_path, [queued()])
    rig.forge.by_pr[1] = facts(draft=True)
    rig.tick()
    assert rig.queue().entries[0].state == "queued"


def test_head_change_returns_to_queued(tmp_path):
    rig = Rig(tmp_path, [make_entry(pr=1, state="ready", ready_at="2026-12-20T11:00:00Z")])
    rig.pause()
    rig.forge.by_pr[1] = facts(head_sha=B)
    rig.tick()
    entry = rig.queue().entries[0]
    assert entry.state == "queued" and entry.ready_at is None


def test_conflict_leaves_and_batch_starts_with_two(tmp_path):
    rig = Rig(tmp_path, [queued(1, A), queued(2, B), queued(3, C)])
    rig.git.heads = {1: A, 2: B, 3: C}
    rig.git.conflict_shas = {B}
    report = rig.tick()
    queue = rig.queue()
    bad = queue.entries[1]
    assert (bad.state, bad.failure_reason) == ("failed", "conflict")
    assert "needs-owner" in bad.labels and bad.events[-1].note == "rebase needed"
    assert report.started == queue.batches[0].id
    assert [m["pr"] for m in queue.batches[0].members] == [1, 3]
    assert [e.state for e in (queue.entries[0], queue.entries[2])] == ["testing", "testing"]
    assert rig.sink == ["board"]


def test_untrusted_hotfix_label_is_dropped(tmp_path):
    rig = Rig(tmp_path, [queued()])
    rig.pause()
    rig.forge.by_pr[1] = facts(labels=("hotfix",))
    rig.forge.actors["hotfix"] = "stranger"
    rig.tick()
    assert "hotfix" not in rig.queue().entries[0].labels
