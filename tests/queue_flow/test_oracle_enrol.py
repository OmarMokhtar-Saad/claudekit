"""Oracle enrol stage and the facade: enrol once, pin, sha_missing, disabled, stage order."""
from __future__ import annotations

from dataclasses import replace

from claudekit.queue import oracle_ci, oracle_clean, oracle_enrol, oracle_hold, oracle_start
from tests.queue_flow.helpers.fakes import NOW
from tests.queue_flow.helpers.oracle_rig import (
    PARENT,
    make,
    make_oracle,
    step,
    would_land_queue,
)


def test_enrolled_once_with_landing_time_and_pin(tmp_path):
    rig = make(tmp_path)
    step(rig, allow_start=False)
    step(rig, allow_start=False)
    entries = rig.journal.load("demo").entries
    assert [e.parent_id for e in entries] == [PARENT]
    assert entries[0].would_land_at == "2026-12-20T11:50:00Z"
    assert entries[0].seed == "n" * 32
    assert [c for c in rig.git.calls if c[0] == "pin"] == [("pin", PARENT, entries[0].staging_sha)]
    assert rig.pro.started == []


def test_batch_finished_before_since_is_not_enrolled(tmp_path):
    rig = make_oracle(tmp_path, queue=would_land_queue([PARENT]))
    rig.journal.ensure("demo", NOW)  # since = 12:00, batch finished 11:50
    step(rig)
    assert rig.journal.load("demo").entries == []


def test_missing_sha_is_unresolved_and_blocks(tmp_path):
    rig = make(tmp_path)
    sha = rig.store.load("demo").batches[0].staging_sha
    rig.git.missing.add(sha)
    report = step(rig)
    entry = rig.journal.load("demo").entries[0]
    assert (entry.state, entry.tries, entry.cleaned) == ("unresolved", ["sha_missing"], True)
    assert f"oracle_sha_missing:{PARENT}" in report.notes
    assert not any(c[0] == "pin" for c in rig.git.calls)


def test_red_and_cancelled_batches_are_never_enrolled(tmp_path):
    rig = make(tmp_path)
    with rig.store.transaction("demo") as queue:
        base = queue.batches[0]
        for n, state in enumerate(("red", "cancelled", "testing")):
            queue.batches.append(replace(base, id=f"b-20261220-bbbb0{n}", state=state))
    step(rig, allow_start=False)
    assert [e.parent_id for e in rig.journal.load("demo").entries] == [PARENT]


def test_disabled_oracle_writes_nothing_and_calls_nothing(tmp_path):
    rig = make(tmp_path)
    rig.oracle.deps = replace(rig.oracle.deps, enabled=False)
    before = (rig.state_dir / "oracle" / "demo.json").read_text()
    report = step(rig)
    assert (rig.state_dir / "oracle" / "demo.json").read_text() == before
    assert rig.git.calls == [] and rig.pro.started == [] and report.notes == []
    assert rig.oracle.holds_runner("demo") is False


def test_failure_becomes_a_report_note(tmp_path):
    rig = make(tmp_path)
    rig.oracle.deps = replace(rig.oracle.deps, git_for=lambda repo: 1 / 0)
    assert "oracle_failed:ZeroDivisionError" in step(rig).notes


def test_stage_order_is_enrol_poll_start_ci_clean(tmp_path, monkeypatch):
    rig = make(tmp_path)
    step(rig)  # enrols and starts: an entry now holds the runner
    seen = []
    for mod, name in ((oracle_enrol, "enrol"), (oracle_hold, "poll"), (oracle_start, "start_one"),
                      (oracle_ci, "ci_stage"), (oracle_clean, "clean")):
        monkeypatch.setattr(mod, name, lambda *a, _n=name, **k: seen.append(_n))
    step(rig)
    assert seen == ["enrol", "poll", "start_one", "ci_stage", "clean"]
    assert rig.oracle.holds_runner("demo") is True


def test_holds_runner_false_without_a_journal(tmp_path):
    rig = make_oracle(tmp_path)
    assert rig.oracle.holds_runner("demo") is False
