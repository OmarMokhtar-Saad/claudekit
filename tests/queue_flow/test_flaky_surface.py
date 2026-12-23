"""Tests that passed on retry are stored, shown on the PR and alerted (F1-F10)."""
from __future__ import annotations

from claudekit.queue.dispatch_reconcile import Reconciler, Verdict, Waits, _apply_verdict
from claudekit.queue.gh_comment import comment_body
from claudekit.queue.github_surface import desired_status
from claudekit.queue.outage import healthy
from claudekit.queue.schema import batch_from_dict, to_dict
from claudekit.queue.schema_types import Batch
from tests.queue_flow.helpers import oracle_rig
from tests.queue_flow.helpers.dispatch_fakes import FakeRunEnv
from tests.queue_flow.helpers.fakes import NOW, SHA, make_entry
from tests.queue_flow.helpers.lease_rig import reply, started
from tests.queue_flow.test_github_surface import batch, queue_of, step, surface
from tests.queue_flow.test_waived_comment import COMMENTS, bodies

FLAKY = "tests/test_a.py::test_flaky"
OTHER = "tests/test_b.py::TestB::test_slow"
MANY = ["tests/test_a.py::test_%d" % i for i in range(25)]
LINE = f"- Flaky (failed once, passed on retry): `{FLAKY}`"


def flaky_batch(state: str, *ids: str) -> Batch:
    made = batch(state)
    made.flaky = list(ids or (FLAKY,))
    return made


def green(*ids) -> tuple:
    """(queue, batch) after a green verdict whose result lists ``ids`` as flaky."""
    made = batch("testing")
    queue = queue_of(make_entry(state="testing", batch_id="b1"), made)
    _apply_verdict(queue, made, Verdict("green", result={"flaky_tests": list(ids)}), NOW)
    return queue, made


def test_f1_green_verdict_stores_only_valid_ids_and_notes_them():
    queue, made = green(FLAKY, "bad id;", 3)
    assert made.state == "would_land" and made.flaky == [FLAKY]
    note = queue.entries[0].events[-1].note
    assert note.endswith(f"flaky (passed on retry): {FLAKY}")


def test_f2_comment_lists_flaky_only_when_green_and_digest_changes():
    entry = make_entry(state="ready", batch_id="b1")
    for state in ("would_land", "green", "landed"):
        assert LINE in comment_body(entry, flaky_batch(state), NOW)[0].splitlines()
        plain = comment_body(entry, batch(state), NOW)[1]
        assert comment_body(entry, flaky_batch(state), NOW)[1] != plain
    for state in ("red", "testing", "bisecting"):
        assert "Flaky" not in comment_body(entry, flaky_batch(state), NOW)[0]


def test_f3_waived_and_flaky_lines_are_both_present():
    made = flaky_batch("would_land")
    made.waived = [OTHER]
    lines = comment_body(make_entry(state="ready", batch_id="b1"), made, NOW)[0].splitlines()
    assert LINE in lines and f"- Waived (quarantine list): `{OTHER}`" in lines


def test_f4_status_description_counts_the_flaky_tests():
    entry = make_entry(state="testing", batch_id="b1")
    state, text = desired_status(entry, flaky_batch("green"))
    assert state == "success" and text.endswith("1 flaky")


def test_f5_merged_pr_with_only_flaky_still_gets_its_comment(tmp_path):
    made = flaky_batch("landed")
    assert made.waived == []
    run = FakeRunEnv().on(COMMENTS, stdout='{"id": 77}')
    entry = make_entry(state="merged", batch_id=None)
    step(surface(tmp_path, run), queue_of(entry, made), [])
    assert any(FLAKY in call for call in bodies(run))


def test_f6_batch_json_without_flaky_loads_and_round_trips():
    made = flaky_batch("green")
    made.members = [{"pr": 1, "head_sha": SHA}]
    raw = to_dict(made)
    del raw["flaky"]
    assert batch_from_dict(raw).flaky == []
    assert batch_from_dict(to_dict(made)).flaky == [FLAKY]


def test_f7_a_retried_run_is_not_a_healthy_canary():
    assert healthy({"exit": 0}) is True
    assert healthy({"exit": 0, "flaky_tests": [FLAKY]}) is False


def test_f8_oracle_green_with_flaky_ids_is_a_flake(tmp_path):
    rig = oracle_rig.make(tmp_path)
    oracle_rig.step(rig)
    run_id = oracle_rig.entry(rig).run_id
    oracle_rig.finish(rig, 0, flaky_tests=[FLAKY])
    oracle_rig.step(rig)
    done = oracle_rig.entry(rig)
    assert (done.state, done.flake) == ("match", True)
    assert done.first_fail["run_id"] == run_id


def _reconcile(tmp_path, capsys, **result):
    """Reconcile one green reply twice; returns (batch, the ALERT lines of each run)."""
    rig = started(tmp_path)
    reply(rig, "done", exit=0, duration_s=120, **result)
    reconciler = Reconciler(rig.store, rig.pro, rig.clock, Waits(600, 3600), lambda s: None)
    capsys.readouterr()
    alerts = []
    for _ in range(2):
        reconciler.run("demo")
        alerts.append([x for x in capsys.readouterr().out.splitlines() if "ALERT" in x])
    return rig.queue().batches[-1], alerts


def test_f9_one_alert_line_per_rescue(tmp_path, capsys):
    made, (first, second) = _reconcile(tmp_path / "a", capsys, flaky_tests=[FLAKY, OTHER])
    assert first == [f"ALERT demo: flaky rescue in batch {made.id}: {FLAKY}, {OTHER}"]
    assert second == []
    plain, alerts = _reconcile(tmp_path / "b", capsys)
    assert plain.state == "would_land" and alerts == [[], []]


def test_f10_stored_flaky_ids_are_capped_at_20():
    assert green(*MANY)[1].flaky == MANY[:20]
