"""CI look-ahead guards: when it reads nothing, and what an error does."""
from __future__ import annotations

from claudekit.queue.dispatch import _note
from claudekit.queue.dispatch_config import RepoCfg
from claudekit.queue.dispatch_ports import ForgeError
from claudekit.queue.lookahead import Lookahead, narrow
from tests.queue_flow.helpers.fakes import NOW, seed_queue
from tests.queue_flow.helpers.lookahead_fakes import ready, red, sha_of
from tests.queue_flow.helpers.oracle_fakes import FakeCi


def _ci(by_pr):
    ci = FakeCi()
    ci.by_sha = {sha_of(pr): value for pr, value in by_pr.items()}
    return ci


def _events(tmp_path, pick):
    store = seed_queue(tmp_path / "state", "demo", [ready(1), ready(2), ready(3)])
    with store.transaction("demo") as queue:
        pick.annotate(queue, {e.pr: e for e in queue.entries}, _note, NOW)
        return [ev.note for e in queue.entries for ev in e.events]


def test_r6_first_forge_error_stops_the_reads_and_keeps_the_pick(tmp_path):
    ci = _ci({1: red("ci-ok"), 2: ForgeError("ci_forbidden")})
    repo = RepoCfg("o/demo", tmp_path, required_checks=("ci-ok",))
    notes: list = []
    pick = narrow(Lookahead(ci), repo, [ready(1), ready(2), ready(3)], notes.append)
    assert [e.pr for e in pick.members] == [1, 2, 3]
    assert notes == ["lookahead_failed:ci_forbidden"]
    assert len(ci.calls) == 2
    assert _events(tmp_path, pick) == []


def test_r7_one_pr_no_required_checks_or_switched_off_reads_nothing(tmp_path):
    ci = _ci({1: red("ci-ok")})
    repo = RepoCfg("o/demo", tmp_path, required_checks=("ci-ok",))
    bare = RepoCfg("o/demo", tmp_path, required_checks=())
    cases = [(Lookahead(ci), repo, [1]),
             (Lookahead(ci), bare, [1, 2, 3]),
             (None, repo, [1, 2, 3])]
    for lookahead, cfg, prs in cases:
        notes: list = []
        pick = narrow(lookahead, cfg, [ready(pr) for pr in prs], notes.append)
        assert [e.pr for e in pick.members] == prs
        assert notes == []
    assert len(ci.calls) == 0


def test_r15_any_other_error_is_noted_and_keeps_the_pick(tmp_path):
    ci = _ci({2: RuntimeError("boom")})
    repo = RepoCfg("o/demo", tmp_path, required_checks=("ci-ok",))
    notes: list = []
    pick = narrow(Lookahead(ci), repo, [ready(1), ready(2), ready(3)], notes.append)
    assert [e.pr for e in pick.members] == [1, 2, 3]
    assert notes == ["lookahead_failed:RuntimeError"]
    assert len(ci.calls) == 2
