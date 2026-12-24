"""CI look-ahead in the tick: a red PR is kept out of the batch, then tested alone."""
from __future__ import annotations

from claudekit.queue.dispatch_config import RepoCfg
from claudekit.queue.lookahead import Lookahead
from tests.queue_flow.helpers.dispatch_fakes import Rig, facts
from tests.queue_flow.helpers.lookahead_fakes import ready, red, sha_of
from tests.queue_flow.helpers.oracle_fakes import FakeCi, StrictProPort

HELD = "CI red (ci-ok): held back, will be tested alone"
ALONE = "CI red (ci-ok): tested alone"


def _rig(tmp_path):
    """Three ready PRs, PR 2 red on the required check."""
    rig = Rig(tmp_path, [ready(1), ready(2), ready(3)])
    rig.cfg.repos["demo"] = RepoCfg("o/demo", tmp_path / "clone", required_checks=("ci-ok",))
    ci = FakeCi()
    ci.by_sha[sha_of(2)] = red("ci-ok")
    rig.disp.d.pro = StrictProPort()
    rig.disp.d.lookahead = Lookahead(ci)
    rig.git.heads = {pr: sha_of(pr) for pr in (1, 2, 3, 4)}
    return rig


def _entries(rig):
    return {e.pr: e for e in rig.queue().entries}


def _notes(entry):
    return [ev.note for ev in entry.events]


def test_r9_red_pr_stays_out_of_the_batch(tmp_path):
    rig = _rig(tmp_path)
    report = rig.tick()
    (batch,) = rig.queue().batches
    assert [m["pr"] for m in batch.members] == [1, 3]
    held = _entries(rig)[2]
    assert held.state == "ready" and held.batch_id is None
    assert _notes(held)[-1] == HELD
    assert "lookahead_held:2" in report.notes


def test_r10_held_pr_is_tested_alone_next(tmp_path):
    rig = _rig(tmp_path)
    rig.tick()
    first = rig.queue().batches[0]
    rig.disp.d.pro.finish(first.id, first.nonce, first.staging_sha)
    with rig.store.transaction("demo") as queue:
        queue.entries.append(ready(4))
    rig.forge.by_pr[4] = facts(head_sha=sha_of(4))
    report = rig.tick()
    (second,) = [b for b in rig.queue().batches if b.id != first.id]
    assert [m["pr"] for m in second.members] == [2]
    assert "lookahead_isolate:2" in report.notes
    entries = _entries(rig)
    assert ALONE in _notes(entries[2])
    assert entries[4].state == "ready" and entries[4].batch_id is None
    assert not [n for n in _notes(entries[4]) if n.startswith("CI red")]
