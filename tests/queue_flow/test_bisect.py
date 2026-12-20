"""Bisector happy paths: culprit search, flaky outcome, probe construction, single member."""
from __future__ import annotations

from claudekit.queue import batch
from tests.queue_flow.helpers.bisect_rig import BASE, BID, REPO, Rig, bad_pr, head


def red_rig(tmp_path, pr=3, **kw):
    rig = Rig(tmp_path, **kw)
    rig.pro.exit_for = bad_pr(pr, rig.git)
    return rig


def test_culprit_pr3_in_four_runs_and_others_requeue(tmp_path):
    rig = red_rig(tmp_path)
    result = rig.run()
    assert (result.kind, result.batch_id, result.runs) == ("culprit", BID, 4)
    assert len(rig.pro.probe_calls) == 3 and len(rig.pro.calls) == 4
    queue = rig.queue()
    assert rig.entry(3).state == "failed"
    assert [e.pr for e in batch.select(queue, (), 4)] == [1, 2, 4]
    assert rig.entry(3).failure_reason == "bisect_culprit" and rig.entry(3).attempts == 1
    assert queue.batches[0].state == "red" and queue.batches[0].finished_at
    assert rig.sidecar.load(BID) is None


def test_all_reruns_pass_is_flaky(tmp_path):
    rig = Rig(tmp_path)
    result = rig.run()
    assert (result.kind, result.runs) == ("flaky", 3)
    assert len(rig.pro.calls) == 3 and "open_tree" not in rig.git.names()
    for pr in (1, 2, 3, 4):
        entry = rig.entry(pr)
        assert entry.state == "ready" and entry.batch_id is None and entry.attempts == 0
        assert "flaky" in entry.events[-1].note
    assert rig.queue().batches[0].finished_at


def test_probe_built_on_base_with_ordered_merges(tmp_path):
    rig = red_rig(tmp_path)
    rig.run()
    calls, probes = rig.git.calls, rig.pro.probe_calls
    opens = [i for i, c in enumerate(calls) if c[0] == "open_tree"]
    assert len(opens) == 3 and all(calls[i][2] == BASE for i in opens)
    for k, start in enumerate(opens, 1):
        end = opens[k] if k < len(opens) else len(calls)
        seg = calls[start:end]
        assert [c[1] for c in seg if c[0] == "merge"] == [head(n) for n in range(1, k + 1)]
        assert [c[0] for c in seg][-2:] == ["push_batch", "close_tree"]
        pid = seg[0][1]
        assert probes[k - 1][0] == pid and probes[k - 1][1] == rig.git.heads[pid]


def test_single_member_is_culprit_with_no_runs(tmp_path):
    rig = Rig(tmp_path, attempts=(0,))
    result = rig.run()
    assert (result.kind, result.runs) == ("culprit", 0) and not rig.pro.calls
    assert rig.entry(1).state == "failed"


def test_third_failure_flags_needs_owner(tmp_path):
    rig = red_rig(tmp_path, attempts=(0, 0, 2, 0))
    rig.run()
    assert batch.NEEDS_OWNER in rig.entry(3).labels and rig.entry(3).attempts == 3
    assert batch.NEEDS_OWNER not in rig.entry(1).labels


def test_last_member_culprit_by_elimination(tmp_path):
    rig = red_rig(tmp_path, pr=4)
    result = rig.run()
    assert result.kind == "culprit" and rig.entry(4).state == "failed"
    assert len(rig.pro.probe_calls) == 3


def test_idle_without_bisecting_batch(tmp_path):
    rig = red_rig(tmp_path)
    rig.run()
    assert rig.bisector.step(REPO).kind == "idle"
