"""``QuarantinePro`` in front of the reconciler: what is waived, journaled and blocked."""
from __future__ import annotations

from datetime import datetime, timezone

from claudekit.queue.dispatch_reconcile import Reconciler, Waits
from claudekit.queue.quarantine_journal import QuarantineJournal
from claudekit.queue.quarantine_pro import QuarantinePro
from tests.queue_flow.helpers.lease_rig import reply, started

A = "tests/test_a.py::test_slow"
B = "tests/test_a.py::test_other"


def _journal(tmp_path):
    return QuarantineJournal(tmp_path / "quarantine.log", lambda: datetime.now(timezone.utc))


def _red(tmp_path, failed, active, journal=None):
    """Reconcile one red reply through the wrapper; returns (rig, batch state, journal)."""
    rig = started(tmp_path)
    reply(rig, "done", exit=1, duration_s=120, failed_tests=failed, failures_accounted=True)
    journal = journal or _journal(tmp_path)
    pro = QuarantinePro(rig.pro, "demo", frozenset(active), journal)
    reconciler = Reconciler(rig.store, pro, rig.clock, Waits(600, 3600), lambda s: None)
    reconciler.run("demo")
    reconciler.run("demo")
    return rig, rig.queue().batches[-1].state, journal


def test_other_failure_stays_red(tmp_path):
    _, state, _ = _red(tmp_path, [A, B], {A})
    assert state in ("red", "bisecting")


def test_only_quarantined_would_land_with_note_and_one_hit(tmp_path):
    rig, state, journal = _red(tmp_path, [A], {A})
    assert state not in ("red", "bisecting")
    assert f"waived (quarantine list): {A}" in str(rig.queue())
    assert [h["tests"] for h in journal.recent_hits("demo")] == [[A]]


def test_no_list_behaves_as_before(tmp_path):
    _, state, journal = _red(tmp_path, [A], set())
    assert state in ("red", "bisecting")
    assert not journal.path.exists()


def test_unwritable_journal_stays_red(tmp_path):
    (tmp_path / "quarantine.log").mkdir()
    _, state, journal = _red(tmp_path, [A], {A})
    assert state in ("red", "bisecting")
    assert journal.record_hit("demo", "b", "s", "suite", [A]) is False


class _Port:
    def __init__(self, reply_):
        self.reply = reply_

    def status(self, batch_id, nonce=None):
        return self.reply


def _section(failed):
    return {"sha": "d" * 40, "result": {"exit": 1, "failed_tests": failed,
                                        "failures_accounted": True}}


def test_failing_rerun_is_filtered_and_gets_its_own_record(tmp_path):
    journal = _journal(tmp_path)
    suite = _Port({"suite": _section([A])})
    QuarantinePro(suite, "demo", frozenset({A}), journal).status("b1")
    rerun = _Port({"failing": _section([B])})
    pro = QuarantinePro(rerun, "demo", frozenset({A, B}), journal)
    first, second = pro.status("b1"), pro.status("b1")
    assert first["failing"]["result"]["exit"] == second["failing"]["result"]["exit"] == 0
    assert [h["section"] for h in journal.recent_hits("demo")] == ["suite", "failing"]
    assert rerun.reply["failing"]["result"]["exit"] == 1  # the port's dict is not mutated
