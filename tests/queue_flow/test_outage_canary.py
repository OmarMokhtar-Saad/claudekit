"""The canary during an outage: verdicts, charging, waiting, config removal and its branch."""
from __future__ import annotations

from typing import Any

import pytest

from claudekit.queue.bisect import Bisector
from tests.queue_flow.helpers import canary_rig as cr
from tests.queue_flow.helpers.dispatch_fakes import facts
from tests.queue_flow.helpers.outage_rig import CAP, down, ready
from tests.queue_flow.helpers.reaper_fakes import OTHER, FakeReaperGit

OK = {"exit": 0}
WAIVED = {"exit": 0, "quarantined_failed": ["tests/t.py::test_x"]}
BAD = [{"exit": 1}, {"exit": 0, "infra_fault": True}, WAIVED, {"exit": False}, "junk", None]
NOT_ACCEPTED = {**{k: {"ok": False, "kind": k} for k in ("busy", "mismatch")}, "unreachable": down}


def _tick(rig: Any, advance_s: int = 1) -> Any:
    report = rig.tick(advance_s)
    assert not [n for n in report.notes if n.startswith("canary_failed")]
    return report


def _run(rig: Any) -> Any:
    return (cr.record(rig) or {}).get("run")


def _asked(tmp_path: Any, entries: Any = None) -> Any:
    """A suspect outage whose canary the runner has accepted."""
    rig = cr.canary_rig(tmp_path, entries)
    cr.suspect(rig)
    _tick(rig)
    assert _run(rig)["asked"] is True
    return rig


def _attempts(rig: Any) -> Any:
    return [e.attempts for e in rig.queue().entries]


def test_a_healthy_canary_charges_each_suspect_once(tmp_path):
    rig = _asked(tmp_path, [ready(1), ready(2)])
    cr.answer_canary(rig, result=OK)
    assert "canary_passed" in _tick(rig).notes and cr.record(rig) is None
    assert _attempts(rig) == [1, 1]
    rig.pro.replies.pop("status")
    _tick(rig)
    assert cr.starts(rig) == 1 and _attempts(rig) == [1, 1]


@pytest.mark.parametrize("result", BAD)
def test_a_bad_canary_charges_nobody_and_waits_for_the_interval(tmp_path, result):
    rig = _asked(tmp_path)
    first = _run(rig)["id"]
    cr.answer_canary(rig, result=result)
    assert "canary_fault" in _tick(rig).notes
    assert (cr.record(rig)["state"], cr.record(rig)["suspects"]) == ("outage", [])
    for _ in range(8):
        _tick(rig, 100)
    assert len(cr.asks(rig)) == 1 and cr.starts(rig) == 0
    _tick(rig, 100)
    assert len(cr.asks(rig)) == 2 and _run(rig)["id"] != first
    cr.answer_canary(rig, result=OK)
    _tick(rig)
    assert cr.record(rig) is None and _attempts(rig) == [0]
    _tick(rig)
    assert cr.starts(rig) == 1


@pytest.mark.parametrize("verb", ["status", "failing"])
def test_a_lost_or_refused_canary_is_a_fault(tmp_path, verb):
    rig = cr.canary_rig(tmp_path)
    cr.suspect(rig)
    if verb == "failing":
        rig.pro.replies["failing"] = {"ok": False, "kind": "error"}
    else:
        _tick(rig)
        cr.answer_canary(rig, "lost")
    assert "canary_fault" in _tick(rig).notes
    assert _run(rig) is None and cr.record(rig)["state"] == "outage"


def test_suspects_that_changed_are_not_charged_or_revived(tmp_path):
    rig = _asked(tmp_path, [ready(1), ready(2), ready(3)])
    with rig.store.transaction("demo") as queue:
        moved, demoted, removed = queue.entries
        moved.head_sha, demoted.state, removed.state = "e" * 40, "queued", "removed"
    rig.forge.by_pr[2] = facts(head_sha=demoted.head_sha, draft=True)
    cr.answer_canary(rig, result=OK)
    assert "canary_passed" in _tick(rig).notes
    assert _attempts(rig) == [0, 0, 0]
    assert [e.state for e in rig.queue().entries[1:]] == ["queued", "removed"]


@pytest.mark.parametrize("kind", sorted(NOT_ACCEPTED))
def test_a_run_not_accepted_is_asked_again_unchanged(tmp_path, kind):
    rig = cr.canary_rig(tmp_path)
    cr.suspect(rig)
    rig.pro.replies["failing"] = NOT_ACCEPTED[kind]
    _tick(rig)
    assert "canary_fault" not in _tick(rig, 1000).notes and _run(rig)["asked"] is False
    rig.pro.replies.pop("failing")
    _tick(rig)
    assert len(cr.asks(rig)) == 3 and all(a == cr.asks(rig)[0] for a in cr.asks(rig))
    assert _run(rig)["asked_at"] != _run(rig)["created_at"]
    assert "canary_fault" not in _tick(rig, 500).notes and _run(rig)["asked"] is True


@pytest.mark.parametrize("kind", sorted(NOT_ACCEPTED))
def test_a_run_never_accepted_is_dropped_past_the_cap(tmp_path, kind):
    rig = cr.canary_rig(tmp_path)
    cr.suspect(rig)
    rig.pro.replies["failing"] = NOT_ACCEPTED[kind]
    _tick(rig)
    assert "canary_fault" not in _tick(rig, CAP + 1).notes
    assert _run(rig) is None and cr.record(rig)["state"] == "suspect"


def test_an_asked_run_with_the_runner_unreachable_is_dropped_past_the_cap(tmp_path):
    rig = _asked(tmp_path)
    rig.pro.replies["status"] = down
    assert "canary_fault" not in _tick(rig, CAP - 10).notes and _run(rig) is not None
    assert "canary_fault" not in _tick(rig, 20).notes and _run(rig) is None
    assert cr.record(rig)["state"] == "suspect" and _attempts(rig) == [0]


def test_a_running_reply_is_a_heartbeat_and_silence_is_a_fault(tmp_path):
    rig = _asked(tmp_path)
    cr.answer_canary(rig, "running")
    before = _run(rig)["asked_at"]
    _tick(rig, 500)
    assert _run(rig)["asked_at"] > before
    cr.answer_canary(rig, "running", nonce="f" * 32)
    assert "canary_fault" not in _tick(rig, 500).notes
    assert "canary_fault" in _tick(rig, 200).notes


def test_a_suspended_run_is_asked_again_with_the_same_id(tmp_path):
    rig = _asked(tmp_path)
    cr.answer_canary(rig, result={"suspended": True, "infra_fault": True})
    assert "canary_fault" not in _tick(rig).notes and _run(rig)["asked"] is False
    _tick(rig)
    assert cr.asks(rig)[1] == cr.asks(rig)[0] and _run(rig)["asked"] is True


def test_a_live_run_is_polled_when_no_new_one_is_due(tmp_path):
    rig = _asked(tmp_path)
    with rig.store.transaction("demo") as queue:
        queue.outage = dict(queue.outage, state="outage", probe_at=_run(rig)["created_at"])
    cr.answer_canary(rig, result=OK)
    assert "canary_passed" in _tick(rig).notes


@pytest.mark.parametrize("bisect_raises", [False, True])
def test_removing_the_tests_clears_the_outage(tmp_path, monkeypatch, bisect_raises):
    rig = _asked(tmp_path)
    if bisect_raises:
        def boom(self: Any, repo: str) -> Any:
            raise RuntimeError("boom")

        monkeypatch.setattr(Bisector, "step", boom)
    cr.enable(rig.disp, tests=())
    assert "outage_cleared" in _tick(rig).notes
    assert cr.record(rig) is None and _attempts(rig) == [0]
    _tick(rig)
    assert cr.starts(rig) == 1


def test_a_git_error_drops_the_run_without_a_fault(tmp_path):
    rig = cr.canary_rig(tmp_path)
    cr.suspect(rig)

    def fail(name: str) -> None:
        if name == "push_batch":
            raise RuntimeError("boom")

    rig.git.on_call = fail
    assert "canary_failed:RuntimeError" in rig.tick(1).notes
    assert _run(rig) is None and cr.record(rig)["state"] == "suspect"


@pytest.mark.parametrize("end", ["pass", "fail", "drop", "moved"])
def test_the_canary_branch_is_deleted_unless_it_moved(tmp_path, end):
    rig, git = _asked(tmp_path), FakeReaperGit()
    rig.disp.d.reaper_for = lambda repo: git
    run = _run(rig)
    branch = f"queue/batch-{run['id']}"
    git.add_batch(run["id"], run["sha"])
    if end == "moved":
        git.remote[branch] = OTHER
    if end == "drop":
        rig.pro.replies["status"] = down
        _tick(rig, CAP + 1)
    else:
        cr.answer_canary(rig, result={"exit": 1} if end == "fail" else OK)
        _tick(rig)
    assert _run(rig) is None and branch not in git.local
    assert git.remote == ({branch: OTHER} if end == "moved" else {})
