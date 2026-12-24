"""CI look-ahead: which picked PRs join the batch, and what each red one is told."""
from __future__ import annotations

from claudekit.queue.dispatch import _note
from claudekit.queue.dispatch_config import RepoCfg
from claudekit.queue.forge_ci import CiFacts, summarize
from claudekit.queue.lookahead import Lookahead, narrow
from tests.queue_flow.helpers.fakes import NOW, seed_queue
from tests.queue_flow.helpers.lookahead_fakes import ready, red, sha_of
from tests.queue_flow.helpers.oracle_fakes import FakeCi


def _run(tmp_path, by_pr, required=("ci-ok",)):
    ci = FakeCi()
    ci.by_sha = {sha_of(pr): value for pr, value in by_pr.items()}
    repo = RepoCfg("o/demo", tmp_path, required_checks=required)
    notes: list = []
    pick = narrow(Lookahead(ci), repo, [ready(1), ready(2), ready(3)], notes.append)
    return pick, [e.pr for e in pick.members], notes, ci


def _events(tmp_path, pick, times=1):
    """Seed the three picked PRs, annotate them, and return each PR's event notes."""
    store = seed_queue(tmp_path / "state", "demo", [ready(1), ready(2), ready(3)])
    with store.transaction("demo") as queue:
        live = {e.pr: e for e in queue.entries}
        for _ in range(times):
            pick.annotate(queue, live, _note, NOW)
        return {pr: [ev.note for ev in e.events] for pr, e in live.items()}


def test_r1_red_later_pr_is_held_back(tmp_path):
    pick, members, notes, ci = _run(tmp_path, {2: red("ci-ok")})
    assert members == [1, 3]
    assert notes == ["lookahead_held:2"]
    assert len(ci.calls) == 3
    events = _events(tmp_path, pick)
    assert events[2][-1] == "CI red (ci-ok): held back, will be tested alone"
    assert events[1] == [] and events[3] == []


def test_r2_red_first_pr_is_tested_alone_once(tmp_path):
    pick, members, notes, ci = _run(tmp_path, {1: red("ci-ok")})
    assert members == [1]
    assert notes == ["lookahead_isolate:1"]
    assert len(ci.calls) == 3
    events = _events(tmp_path, pick, times=2)
    assert events[1] == ["CI red (ci-ok): tested alone"]


def test_r3_three_different_failures_mean_the_repo_is_red(tmp_path):
    pick, members, notes, ci = _run(
        tmp_path, {1: red("ci-ok"), 2: red("lint"), 3: red("security-scan")},
        required=("ci-ok", "lint", "security-scan"))
    assert members == [1, 2, 3]
    assert notes == ["lookahead_repo_red:ci-ok,lint,security-scan"]
    assert len(ci.calls) == 3
    assert _events(tmp_path, pick) == {1: [], 2: [], 3: []}


def test_r4_the_queues_own_status_never_counts(tmp_path):
    _, members, notes, ci = _run(tmp_path, {1: red("ck-queue"), 2: red("ci-ok")},
                                 required=("ci-ok", "ck-queue"))
    assert members == [1, 3]
    assert notes == ["lookahead_held:2"]
    assert len(ci.calls) == 3


def test_r5_pending_and_unknown_are_not_red(tmp_path):
    _, members, notes, ci = _run(
        tmp_path, {1: CiFacts("pending"), 2: CiFacts("unknown"), 3: red("ci-ok")})
    assert members == [1, 2]
    assert notes == ["lookahead_held:3"]
    assert len(ci.calls) == 3


def test_r8_an_optional_check_never_counts(tmp_path):
    _, members, notes, ci = _run(tmp_path, {1: red("advisory"), 2: red("ci-ok")})
    assert members == [1, 3]
    assert notes == ["lookahead_held:2"]
    assert len(ci.calls) == 3


def test_r13_two_prs_sharing_a_failure_mean_the_repo_is_red(tmp_path):
    pick, members, notes, ci = _run(tmp_path, {2: red("ci-ok"), 3: red("ci-ok")})
    assert members == [1, 2, 3]
    assert notes == ["lookahead_repo_red:ci-ok"]
    assert len(ci.calls) == 3
    assert _events(tmp_path, pick) == {1: [], 2: [], 3: []}


def test_r14_two_different_failures_are_both_held(tmp_path):
    _, members, notes, ci = _run(tmp_path, {2: red("ci-ok"), 3: red("security-scan")},
                                 required=("ci-ok", "security-scan"))
    assert members == [1]
    assert notes == ["lookahead_held:2", "lookahead_held:3"]
    assert len(ci.calls) == 3


def _check(ident, name, conclusion):
    return {"id": ident, "name": name, "status": "completed", "conclusion": conclusion}


def test_r16_a_cancelled_job_counts_only_through_ci_ok(tmp_path):
    cancelled = _check(1, "coverage", "cancelled")
    _, members, notes, ci = _run(tmp_path, {
        2: summarize([cancelled, _check(2, "ci-ok", "failure")], []),
        3: summarize([cancelled, _check(2, "ci-ok", "success")], []),
    })
    assert members == [1, 3]
    assert notes == ["lookahead_held:2"]
    assert len(ci.calls) == 3
