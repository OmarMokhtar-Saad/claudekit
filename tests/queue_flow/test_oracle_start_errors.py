"""Decision 9: what each start reply does to the journal (retry, adopt, charge, give up)."""
from __future__ import annotations

import pytest

from claudekit.queue.oracle_types import oracle_id
from claudekit.queue.pro_client import ProUnreachable
from tests.queue_flow.helpers.oracle_rig import PARENT, entry, make, step

RUN0 = oracle_id(PARENT, 0)
FOREIGN = {"batch_id": "b-20261220-ffffff"}


def reply(error, **extra):
    return {"ok": False, "kind": "error", "error": error, **extra}


def unreachable(*args):
    raise ProUnreachable("down")


def _unreachable(rig):
    rig.pro.start = unreachable


def _push_fail(rig):
    rig.git.push_error = "push"


def _foreign_busy(rig):
    rig.pro.busy = FOREIGN


def _error(name):
    return lambda rig: rig.pro.start_errors.append(reply(name))


NO_CHARGE = [("unreachable", _unreachable), ("push", _push_fail), ("busy", _foreign_busy),
             ("guard", _error("lock_guard_timeout")), ("unreadable", _error("lock_unreadable"))]


@pytest.mark.parametrize("name,setup", NO_CHARGE, ids=[n for n, _ in NO_CHARGE])
def test_no_charge_replies_retry_the_same_id(tmp_path, name, setup):
    rig = make(tmp_path)
    setup(rig)
    step(rig)
    e = entry(rig)
    assert (e.state, e.attempts, e.tries, e.run_ids, e.stuck) == ("pending", 0, [], [], 1)
    rig.pro.__dict__.pop("start", None)
    rig.pro.busy, rig.git.push_error = None, None
    step(rig)
    e = entry(rig)
    assert (e.state, e.run_ids, e.stuck) == ("running", [RUN0], 0)


def test_twenty_no_charge_failures_add_the_stuck_note_but_no_charge(tmp_path):
    rig = make(tmp_path)
    rig.pro.busy = FOREIGN
    notes = [step(rig).notes for _ in range(20)]
    assert "oracle_start_stuck:" + PARENT not in sum(notes[:19], [])
    assert "oracle_start_stuck:" + PARENT in notes[19]
    e = entry(rig)
    assert (e.tries, e.attempts, e.state) == ([], 0, "pending")


ADOPT = [("already", reply("already_run")),
         ("own_busy", {"ok": False, "kind": "busy", "error": "busy", "holder": {"batch_id": RUN0}})]


@pytest.mark.parametrize("name,answer", ADOPT, ids=[n for n, _ in ADOPT])
def test_adopt_replies_make_the_entry_running(tmp_path, name, answer):
    rig = make(tmp_path)
    rig.pro.start_errors.append(answer)
    step(rig)
    e = entry(rig)
    assert (e.state, e.attempts, e.run_ids, e.run_id) == ("running", 1, [RUN0], RUN0)
    assert e.started_at == e.fresh_at


def _crash_plain(rig):
    pass


def _crash_finished(rig):
    e = entry(rig)
    rig.pro.finish(e.run_id, e.nonce, e.staging_sha, 0)


def _crash_own_busy(rig):
    rig.pro.running.clear()
    rig.pro.busy = {"batch_id": RUN0}


@pytest.mark.parametrize("variant", [_crash_plain, _crash_finished, _crash_own_busy])
def test_crash_between_start_and_save_adopts_without_a_second_suite(tmp_path, variant):
    rig = make(tmp_path)
    path = rig.state_dir / "oracle" / "demo.json"
    step(rig, allow_start=False)
    before = path.read_text()
    step(rig)
    variant(rig)
    path.write_text(before)  # the journal write after start was lost
    assert entry(rig).state == "pending"
    step(rig)
    e = entry(rig)
    assert (e.state, e.run_ids, e.attempts) in (("running", [RUN0], 1), ("match", [RUN0], 1))
    assert set(rig.pro.started) == {RUN0} and len(rig.pro.running | rig.pro.finished) <= 1


@pytest.mark.parametrize("error", ["worktree_failed", "spawn_failed", "fetch_failed", "weird"])
def test_charged_errors_consume_the_id(tmp_path, error):
    rig = make(tmp_path)
    rig.pro.start_errors.append(reply(error))
    step(rig, allow_start=True)
    e = entry(rig)
    assert e.attempts >= 1 and e.run_ids[0] == RUN0 and e.tries[0] == error


@pytest.mark.parametrize("error", ["bad_sha", "bad_nonce", "bad_batch_id", "bad_verb",
                                   "sha_mismatch"])
def test_deterministic_errors_are_unresolved_at_once(tmp_path, error):
    rig = make(tmp_path)
    rig.pro.start_errors.append(reply(error))
    step(rig)
    step(rig)
    e = entry(rig)
    assert (e.state, e.tries, e.attempts, e.run_ids) == (
        "unresolved", [f"deterministic:{error}"], 0, [])
    assert len([c for c in rig.pro.inner.calls if c[0] == "start"]) == 1
