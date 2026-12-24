"""C2: needs-owner label, status and the one comment for held and conflicting PRs."""
from __future__ import annotations

from tests.queue_flow.helpers.dispatch_fakes import FakeRunEnv
from tests.queue_flow.helpers.fakes import make_entry
from tests.queue_flow.test_github_surface import batch, joined, queue_of, step, surface

POST = "-X POST repos/o/demo/issues/1/comments"
PATCH = "-X PATCH repos/o/demo/issues/comments/77"
LABEL_ON = "-X POST repos/o/demo/issues/1/labels -f labels[]=needs-owner"
LABEL_OFF = "-X DELETE repos/o/demo/issues/1/labels/needs-owner"


def fake() -> FakeRunEnv:
    return FakeRunEnv().on(POST, stdout='{"id": 77}')


def count(run: FakeRunEnv, part: str) -> int:
    return sum(part in call for call in joined(run))


def writes(run: FakeRunEnv) -> int:
    return count(run, "-X POST") + count(run, "-X PATCH")


def last_body(run: FakeRunEnv) -> str:
    return [c for c in joined(run) if POST in c or PATCH in c][-1]


def held(**kw):
    kw.setdefault("state", "queued")
    return make_entry(failure_reason="protected_paths", labels=["needs-owner"], **kw)


def conflicted(**kw):
    return make_entry(state="failed", failure_reason="conflict", labels=["needs-owner"], **kw)


def test_failed_conflict_labels_and_comments_once(tmp_path):
    run = fake()
    gh = surface(tmp_path, run)
    queue = queue_of(conflicted())
    step(gh, queue, [])
    assert count(run, LABEL_ON) == 1 and count(run, POST) == 1
    body = last_body(run)
    assert "ck-queue: PR #1 needs the owner" in body
    assert "Rebase needed: the PR conflicts with main." in body
    assert "Next: rebase and push; ck ship queues it again." in body
    before = writes(run)
    step(gh, queue, [])
    assert writes(run) == before


def test_queued_hold_has_status_label_and_comment(tmp_path):
    run = fake()
    step(surface(tmp_path, run), queue_of(held()), [])
    status = next(c for c in joined(run) if "statuses/" in c)
    assert "state=pending" in status and "description=held: protected_paths" in status
    assert count(run, LABEL_ON) == 1
    assert "Held: not eligible (protected_paths)." in last_body(run)
    assert "owner decides with /queue" in last_body(run)


def test_promote_removes_label_and_resolves_comment_once(tmp_path):
    run = fake()
    gh = surface(tmp_path, run)
    entry = held()
    step(gh, queue_of(entry), [])
    entry.state, entry.failure_reason = "ready", None
    entry.labels.clear()
    step(gh, queue_of(entry), [])
    assert count(run, LABEL_OFF) == 1 and count(run, PATCH) == 1
    assert "PR #1 is back in the queue" in last_body(run)
    assert "State: ready." in last_body(run)
    step(gh, queue_of(entry), [])
    assert count(run, PATCH) == 1


def test_merged_drops_label_and_gets_no_entry_body(tmp_path):
    run = fake()
    gh = surface(tmp_path, run)
    entry = held()
    step(gh, queue_of(entry), [])
    entry.state = "merged"
    step(gh, queue_of(entry), [])
    assert count(run, LABEL_OFF) == 1
    assert count(run, POST) == 1 and count(run, PATCH) == 0


def test_hold_ignores_the_old_batch(tmp_path):
    run = fake()
    step(surface(tmp_path, run), queue_of(held(), batch("red")), [])
    assert "needs the owner" in last_body(run)
    assert "batch `b1`" not in last_body(run)


def test_staging_conflict_replaces_the_batch_body(tmp_path):
    run = fake()
    gh = surface(tmp_path, run)
    entry = make_entry(state="testing", batch_id="b1")
    step(gh, queue_of(entry, batch("testing")), [])
    entry.state, entry.failure_reason, entry.batch_id = "failed", "conflict", None
    step(gh, queue_of(entry, batch("testing")), [])
    assert "Rebase needed" in last_body(run) and "batch `b1`" not in last_body(run)
