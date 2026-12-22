"""G1 counter: PASS / COUNTING / FAIL exactly as Decision 7."""
from __future__ import annotations

import json
from datetime import timedelta

import pytest

from claudekit.queue.oracle_report import as_dict, render, summarize
from claudekit.queue.oracle_store import Journal
from claudekit.queue.oracle_types import OracleEntry
from tests.queue_flow.helpers.fakes import NOW

SINCE = "2026-12-01T00:00:00Z"


def ent(n, state="match", ci="ok", landed="2026-12-02T00:00:00Z", **kw):
    return OracleEntry(parent_id=f"b-20261201-{n:06x}", staging_sha="a" * 40, base_sha="b" * 40,
                       members=[], seed="s" * 32, would_land_at=landed, state=state,
                       ci_verdict=ci, **kw)


def journal(entries, since=SINCE):
    return Journal("demo", since, entries=list(entries))


def report(entries, days=8.0, since=SINCE):
    return summarize(journal(entries, since), NOW.replace(year=2026, month=12, day=1,
                                                          hour=0) + timedelta(days=days))


def matches(count):
    return [ent(n) for n in range(count)]


def test_nine_matches_over_eight_days_count_one_more_batch():
    r = report(matches(9))
    assert (r.g1, r.counted, r.remaining_batches, r.remaining_days) == ("COUNTING", 9, 1, 0.0)
    assert "batches remaining 1" in r.blocked_by


def test_ten_matches_need_seven_full_days():
    assert report(matches(10), days=6.9).g1 == "COUNTING"
    assert report(matches(10), days=7.0).g1 == "PASS"
    assert report(matches(10), days=6.9).remaining_days == 0.1


def test_one_mismatch_fails_even_with_many_matches():
    r = report(matches(20) + [ent(99, "mismatch", exit=1, failed_tests=["t::a"])])
    assert (r.g1, r.mismatches, r.mismatch_rows[0]["failed_tests"]) == ("FAIL", 1, ["t::a"])
    assert "restart --yes" in render(r)


def test_failed_ci_on_a_match_fails():
    r = report(matches(10) + [ent(50, ci="failed")])
    assert (r.g1, r.ci_failed) == ("FAIL", 1)


@pytest.mark.parametrize("state", ["pending", "running", "yielding"])
def test_an_undecided_entry_blocks_pass(state):
    r = report(matches(10) + [ent(60, state)])
    assert (r.g1, r.undecided) == ("COUNTING", 1)
    assert "undecided 1" in r.blocked_by


def test_a_confirming_entry_is_undecided():
    r = report(matches(10) + [ent(61, "pending", confirming=True, first_fail={"run_id": "x"})])
    assert r.g1 == "COUNTING" and r.undecided == 1


@pytest.mark.parametrize("reason", ["sha_missing", "suite_timeout", ""])
def test_an_unresolved_entry_blocks_pass(reason):
    r = report(matches(10) + [ent(70, "unresolved", note=reason)])
    assert (r.g1, r.unresolved) == ("COUNTING", 1)
    assert "unresolved 1" in r.blocked_by
    if reason == "suite_timeout":
        assert "suite_timeout" in r.blocked_by


@pytest.mark.parametrize("verdict", ["pending", "unknown"])
def test_ci_pending_or_unknown_blocks_pass(verdict):
    r = report(matches(10) + [ent(80, ci=verdict)])
    assert r.g1 == "COUNTING"
    assert f"ci_{verdict} 1" in r.blocked_by


def test_a_member_without_ci_result_blocks_pass():
    r = report(matches(10) + [ent(81, ci="unknown", note="oracle_ci_forbidden")])
    assert r.g1 == "COUNTING" and "oracle_ci_forbidden" in r.blocked_by


def test_flakes_are_counted_and_printed_but_never_block():
    r = report(matches(9) + [ent(90, flake=True, first_fail={"run_id": "b-1"})])
    assert (r.g1, r.flakes) == ("PASS", 1)
    assert "flake" in render(r)


def test_entries_before_since_are_ignored():
    r = report(matches(10) + [ent(91, "mismatch", landed="2026-11-30T00:00:00Z")])
    assert (r.g1, r.mismatches, r.counted) == ("PASS", 0, 10)


def test_json_round_trips_and_empty_journal_counts_zero():
    r = report(matches(3))
    assert json.loads(json.dumps(as_dict(r)))["counted"] == 3
    empty = report([], days=0.0)
    assert (empty.g1, empty.counted, empty.remaining_batches) == ("COUNTING", 0, 10)
    assert "counted 0 of 10" in render(empty)


def test_text_prints_the_last_restart_row():
    j = journal(matches(2))
    j.restarts.append({"at": SINCE, "kind": "retry", "counted": 4, "mismatches": 1,
                       "ci_failed": 0, "by": "owner", "reason": "b-x"})
    text = render(summarize(j, NOW))
    assert "last retry" in text and "by owner" in text


def test_free_losses_are_reported():
    lost = ent(95, "unresolved", free_losses=3, note="free_loss_cap", tries=["lost"] * 3)
    r = report([ent(94, "pending", free_losses=2), lost,
                ent(96, landed="2026-11-30T00:00:00Z", free_losses=4)])
    out = as_dict(r)
    assert (r.free_losses, out["free_losses"], out["unresolved_rows"][0]["free_losses"]) == (5, 5, 3)
    text = render(r)
    assert "free re-runs 5" in text
    assert f"unresolved {lost.parent_id}: free_loss_cap (free re-runs 3)" in text


def test_no_free_losses_no_line():
    r = report([ent(97, "unresolved", free_losses=0)])
    assert "free re-runs" not in render(r)
