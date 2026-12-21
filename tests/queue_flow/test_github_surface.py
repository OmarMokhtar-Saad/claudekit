"""S11b: the ck-queue status, needs-owner label and one batch comment (fake gh runner)."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, List

from claudekit.queue.github_surface import GhApi, GithubSurface
from claudekit.queue.schema_types import Batch, Queue
from tests.queue_flow.helpers.dispatch_fakes import FakeRunEnv, Rig
from tests.queue_flow.helpers.fakes import NOW, SHA, make_entry

SLUG = "o/demo"


def surface(tmp_path: Path, run: FakeRunEnv, dry: bool = False,
            say: Callable[[str], Any] = print) -> GithubSurface:
    return GithubSurface(GhApi(run, {}, dry_run=dry, say=say), tmp_path / "gh")


def batch(state: str = "testing", members=(1,), bid: str = "b1") -> Batch:
    return Batch(id=bid, base_sha=SHA, staging_sha=SHA, members=[{"pr": p} for p in members],
                 state=state, nonce="n", started_at="2026-12-20T12:00:00Z", worktree="w")


def queue_of(entry, *batches: Batch) -> Queue:
    queue = Queue("demo")
    queue.entries.append(entry)
    queue.batches.extend(batches)
    return queue


def step(gh: GithubSurface, queue: Queue, log: List[str]) -> None:
    gh.step("demo", SLUG, queue, NOW, log.append)


def joined(run: FakeRunEnv) -> List[str]:
    return [" ".join(argv) for argv in run.argvs()]


def test_status_text_for_waiting_testing_green_failed(tmp_path):
    cases = [
        (make_entry(state="queued", position=2), [], "state=pending", "waiting"),
        (make_entry(state="testing", batch_id="b1"), [batch("testing")], "state=pending",
         "testing in batch b1"),
        (make_entry(state="testing", batch_id="b1"), [batch("green")], "state=success",
         "green in batch b1"),
        (make_entry(state="failed", failed_tests=["t::x"]), [], "state=failure", "failed: t::x"),
    ]
    for i, (entry, batches, state, text) in enumerate(cases):
        run = FakeRunEnv()
        step(surface(tmp_path / str(i), run), queue_of(entry, *batches), [])
        call = next(c for c in joined(run) if f"statuses/{SHA}" in c)
        assert state in call and text in call and "context=ck-queue" in call


def test_label_added_then_removed(tmp_path):
    run = FakeRunEnv()
    gh = surface(tmp_path, run)
    entry = make_entry(state="queued", labels=["needs-owner"])
    step(gh, queue_of(entry), [])
    assert any("-X POST repos/o/demo/issues/1/labels -f labels[]=needs-owner" in c
               for c in joined(run))
    entry.labels.clear()
    step(gh, queue_of(entry), [])
    assert any("-X DELETE repos/o/demo/issues/1/labels/needs-owner" in c for c in joined(run))


def test_second_batch_patches_same_comment(tmp_path):
    run = FakeRunEnv().on("-X POST repos/o/demo/issues/1/comments", stdout='{"id": 77}')
    gh = surface(tmp_path, run)
    entry = make_entry(state="testing", batch_id="b1")
    step(gh, queue_of(entry, batch("testing")), [])
    entry.batch_id = "b2"
    step(gh, queue_of(entry, batch("testing", (1, 2), "b2")), [])
    calls = joined(run)
    assert sum("-X POST repos/o/demo/issues/1/comments" in c for c in calls) == 1
    assert any("-X PATCH repos/o/demo/issues/comments/77" in c and "b2" in c for c in calls)


def test_api_502_is_logged_not_raised(tmp_path):
    run = FakeRunEnv().on("statuses", code=1, stderr="HTTP 502")
    log: List[str] = []
    step(surface(tmp_path, run), queue_of(make_entry(state="queued")), log)
    assert any("github status #1" in line and "retry next dispatch" in line for line in log)


def test_dry_run_prints_and_never_calls_runner(tmp_path):
    run, said = FakeRunEnv(), []
    gh = surface(tmp_path, run, dry=True, say=said.append)
    step(gh, queue_of(make_entry(state="queued")), [])
    assert run.calls == []
    assert any(line.startswith("DRY gh api -X POST") for line in said)


def test_dispatcher_tick_records_notes_and_does_not_fail(tmp_path):
    rig = Rig(tmp_path, [make_entry(state="queued")])
    run = FakeRunEnv().on("statuses", code=1, stderr="HTTP 502")
    rig.disp.d.github = surface(tmp_path / "ghs", run)
    report = rig.tick()
    assert run.calls
    assert any("github status #1" in note for note in report.notes)
    assert not any(note.startswith("github_failed") for note in report.notes)
