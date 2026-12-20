"""Oracle CI stage (OD4): failed blocks, cancelled/skipped/no CI never count as green."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from claudekit.queue.dispatch_ports import ForgeError
from claudekit.queue.forge_ci import CiFacts, summarize
from claudekit.queue.oracle_ci import aggregate
from tests.queue_flow.helpers.oracle_fakes import forbidden
from tests.queue_flow.helpers.oracle_rig import entry, make
from tests.queue_flow.helpers.oracle_rig import step as oracle_step

CFG = SimpleNamespace(slug="o/demo")


def step(rig):
    return oracle_step(rig, cfg=CFG)


def make_decided(tmp_path, prs_per=1):
    rig = make(tmp_path, prs_per=prs_per)
    step(rig)
    e = entry(rig)
    rig.pro.finish(e.run_id, e.nonce, e.staging_sha, 0)
    step(rig)
    return rig


def test_failed_member_ci_fails_the_ci_verdict_but_not_the_run(tmp_path):
    rig = make(tmp_path)
    rig.ci.default = CiFacts("failed", ("lint",))
    step(rig)
    e = entry(rig)
    rig.pro.finish(e.run_id, e.nonce, e.staging_sha, 0)
    step(rig)
    e = entry(rig)
    assert (e.state, e.ci_verdict) == ("match", "failed")
    assert e.ci_members[0].failed == ["lint"] and rig.ci.calls[0][0] == "o/demo"


def test_pending_is_rechecked_only_after_600_seconds(tmp_path):
    rig = make_decided(tmp_path)  # default CiFacts("ok") settles at once
    assert entry(rig).ci_verdict == "ok"
    rig = make(tmp_path / "p")
    rig.ci.default = CiFacts("pending")
    step(rig)
    e = entry(rig)
    rig.pro.finish(e.run_id, e.nonce, e.staging_sha, 0)
    step(rig)
    calls = len(rig.ci.calls)
    rig.advance(599)
    step(rig)
    assert len(rig.ci.calls) == calls
    rig.advance(2)
    step(rig)
    assert len(rig.ci.calls) == calls + 1 and entry(rig).ci_verdict == "pending"


def test_pending_for_six_hours_becomes_unknown(tmp_path):
    rig = make(tmp_path)
    rig.ci.default = CiFacts("pending")
    step(rig)
    e = entry(rig)
    rig.pro.finish(e.run_id, e.nonce, e.staging_sha, 0)
    step(rig)
    rig.advance(21600)
    step(rig)
    assert entry(rig).ci_verdict == "pending"
    rig.advance(601)
    step(rig)
    assert entry(rig).ci_verdict == "unknown"


def test_forbidden_is_unknown_at_once_with_the_note(tmp_path):
    rig = make(tmp_path)
    rig.ci.default = CiFacts("ok")
    step(rig)
    e = entry(rig)
    rig.ci.by_sha[e.members[0]["head_sha"]] = forbidden()
    rig.pro.finish(e.run_id, e.nonce, e.staging_sha, 0)
    report = step(rig)
    assert entry(rig).ci_verdict == "unknown" and "oracle_ci_forbidden" in report.notes


def test_other_forge_error_stays_pending(tmp_path):
    rig = make(tmp_path)
    step(rig)
    e = entry(rig)
    rig.ci.by_sha[e.members[0]["head_sha"]] = ForgeError("gh_failed")
    rig.pro.finish(e.run_id, e.nonce, e.staging_sha, 0)
    report = step(rig)
    assert entry(rig).ci_verdict == "pending" and "oracle_ci_error" in report.notes


@pytest.mark.parametrize("runs", [
    [{"name": "a", "status": "completed", "conclusion": "cancelled", "id": 1}],
    [{"name": "a", "status": "completed", "conclusion": "skipped", "id": 1}],
    [],
])
def test_cancelled_skipped_and_no_ci_never_count_as_green(runs):
    assert summarize(runs, []).verdict == "unknown"
    assert aggregate([summarize(runs, []).verdict]) == "unknown"


def test_success_next_to_skipped_is_ok_and_lists_the_skipped():
    facts = summarize([{"name": "a", "status": "completed", "conclusion": "success", "id": 1},
                       {"name": "b", "status": "completed", "conclusion": "skipped", "id": 2}], [])
    assert facts.verdict == "ok" and facts.not_counted == ("b",)


def test_aggregate_precedence():
    assert aggregate(["ok", "unknown", "pending", "failed"]) == "failed"
    assert aggregate(["ok", "unknown", "pending"]) == "pending"
    assert aggregate(["ok", "unknown"]) == "unknown"
    assert aggregate(["ok", "ok"]) == "ok" and aggregate([]) == "unknown"
