"""Waived (quarantine list) tests are listed in the PR's batch comment."""
from __future__ import annotations

from typing import List

from claudekit.queue import batch as bt
from claudekit.queue.dispatch_reconcile import Verdict, _apply_verdict
from claudekit.queue.gh_comment import comment_body
from claudekit.queue.schema import batch_from_dict, to_dict
from claudekit.queue.schema_types import Batch, Queue
from tests.queue_flow.helpers.dispatch_fakes import FakeRunEnv
from tests.queue_flow.helpers.fakes import NOW, SHA, make_entry
from tests.queue_flow.test_github_surface import batch, joined, queue_of, step, surface

WAIVED = "tests/test_a.py::test_flaky"
OTHER = "tests/test_b.py::TestB::test_slow"
COMMENTS = "-X POST repos/o/demo/issues/1/comments"


def waived_batch(state: str, *ids: str) -> Batch:
    made = batch(state)
    made.waived = list(ids or (WAIVED,))
    return made


def bodies(run: FakeRunEnv) -> List[str]:
    return [c for c in joined(run) if COMMENTS in c or "-X PATCH" in c]


def test_green_and_landed_comments_list_each_waived_id():
    for state in ("would_land", "green", "landed"):
        entry = make_entry(state="ready", batch_id="b1")
        body, _ = comment_body(entry, waived_batch(state, WAIVED, OTHER), NOW)
        assert f"- Waived (quarantine list): `{WAIVED}`, `{OTHER}`" in body.splitlines()


def test_no_waived_line_for_cancelled_red_or_hostile_ids():
    entry = make_entry(state="ready", batch_id="b1")
    for state in ("cancelled", "red", "testing", "bisecting"):
        assert "Waived" not in comment_body(entry, waived_batch(state), NOW)[0]
    hostile = waived_batch("would_land", "x`\n@owner")
    assert "Waived" not in comment_body(entry, hostile, NOW)[0]


def test_waived_list_changes_the_digest():
    entry = make_entry(state="ready", batch_id="b1")
    plain = comment_body(entry, batch("would_land"), NOW)[1]
    assert comment_body(entry, waived_batch("would_land"), NOW)[1] != plain


def test_list_posted_after_the_pr_landed_before_the_retry(tmp_path):
    failing = FakeRunEnv().on(COMMENTS, code=1, stderr="boom")
    entry = make_entry(state="ready", batch_id="b1")
    made = waived_batch("would_land")
    step(surface(tmp_path, failing), queue_of(entry, made), [])
    entry.state, entry.batch_id, made.state = "merged", None, "landed"
    run = FakeRunEnv().on(COMMENTS, stdout='{"id": 77}')
    step(surface(tmp_path, run), queue_of(entry, made), [])
    assert any(WAIVED in c for c in bodies(run))
    again = FakeRunEnv()
    step(surface(tmp_path, again), queue_of(entry, made), [])
    assert bodies(again) == []


def test_failing_merged_comment_neither_blocks_live_prs_nor_retries_forever(tmp_path):
    gone = make_entry(state="merged", batch_id=None)
    live = make_entry(pr=2, state="ready", batch_id="b2")
    queue = queue_of(gone, waived_batch("landed"))
    queue.entries.append(live)
    queue.batches.append(batch("would_land", (2,), "b2"))
    for n in range(3):
        run, log = FakeRunEnv().on(COMMENTS, code=1, stderr="locked"), []
        step(surface(tmp_path, run), queue, log)
        assert not any("stopped" in line for line in log), log
        assert n or any("issues/2/comments" in c for c in joined(run))
    after = FakeRunEnv()
    step(surface(tmp_path, after), queue, [])
    assert bodies(after) == []


def test_cancelled_and_removed_entries_stay_skipped(tmp_path):
    for state in ("cancelled", "removed"):
        run = FakeRunEnv()
        entry = make_entry(state=state)
        step(surface(tmp_path / state, run), queue_of(entry, waived_batch("landed")), [])
        assert joined(run) == []


def test_green_verdict_stores_the_valid_ids_on_the_batch():
    queue = Queue("demo")
    queue.entries.append(make_entry(state="testing", batch_id="b1"))
    made = batch("testing", (1,))
    queue.batches.append(made)
    result = {"quarantined_failed": [WAIVED, "bad id;", 3]}
    _apply_verdict(queue, made, Verdict("green", result=result), NOW)
    assert made.state == "would_land" and made.waived == [WAIVED]
    assert queue.entries[0].events[-1].note.endswith(f"waived (quarantine list): {WAIVED}")


def test_batch_json_without_waived_loads_and_round_trips():
    made = Batch(id="b1", base_sha=SHA, staging_sha=SHA, members=[{"pr": 1, "head_sha": SHA}],
                 state="green", nonce="n", started_at="2026-12-20T12:00:00Z", worktree="w")
    raw = to_dict(made)
    del raw["waived"]
    assert batch_from_dict(raw).waived == []
    made.waived = [WAIVED]
    assert batch_from_dict(to_dict(made)).waived == [WAIVED]
    assert bt.find_batch(Queue("demo", batches=[made]), "b1") is made
