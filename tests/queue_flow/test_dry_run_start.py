"""Dry-run start half: gates, checks, build and the start reply (S1-S5, S10, S12)."""
from __future__ import annotations

import subprocess
import sys

import pytest

from claudekit.queue import outage
from claudekit.queue.dispatch_ports import DiffInfo
from claudekit.queue.pro_client import ProUnreachable
from tests.queue_flow.helpers.dispatch_fakes import facts
from tests.queue_flow.helpers.dry_fakes import PINNED, STAGED, DryRig
from tests.queue_flow.helpers.fakes import make_entry
from tests.queue_flow.helpers.reaper_fakes import make_batch
from tests.queue_flow.test_approve_protected import PROTECTED, SECRET

OLD = "b" * 40
FILE = DiffInfo(paths=(".claude/settings.json",), lines=1, files=1)


def _queued(**kw):
    return make_entry(pr=7, head_sha=PINNED, author="owner", **kw)


def _gone(*_args):
    raise ProUnreachable("ssh_failed")


def test_request_starts_a_run_without_touching_the_queue(tmp_path):
    r = DryRig(tmp_path)
    r.request()
    before = {p.name: p.read_bytes() for p in r.rig.cfg.state_dir.glob("*.json")}
    r.step()
    run = r.run()
    assert (run["pr"], run["state"], run["staging_sha"]) == (7, "testing", STAGED)
    assert len(run["started_at"]) == 20 and run["head_sha"] == PINNED
    assert r.starts() == [(run["id"], STAGED, run["nonce"])]
    assert r.pending() == [] and r.dry.holds_runner("demo")
    assert {p.name: p.read_bytes() for p in r.rig.cfg.state_dir.glob("*.json")} == before
    r.step()
    assert len(r.starts()) == 1


def test_oldest_request_goes_first(tmp_path):
    r = DryRig(tmp_path, prs=(7, 8))
    r.request(pr=7, at="2026-12-20T11:00:02.000000Z")
    r.request(pr=8, at="2026-12-20T11:00:01.000000Z")
    r.step()
    assert r.run()["pr"] == 8


class _Holding:
    def holds_runner(self, repo):
        return True


@pytest.mark.parametrize("gate", ["ready", "paused", "outage", "bisect", "oracle", "held", "pro"])
def test_gates_block_the_start(tmp_path, gate):
    entries = [make_entry(pr=1, author="owner", state="ready")] if gate == "ready" else []
    r = DryRig(tmp_path, entries, oracle=_Holding() if gate == "oracle" else None)
    r.request()
    if gate == "paused":
        r.rig.pause()
    with r.rig.store.transaction("demo") as queue:
        if gate == "outage":
            outage.trip(queue, r.rig.clock(), "x", [], "batch")
        if gate == "bisect":
            queue.batches.append(make_batch(state="bisecting"))
    if gate == "pro":
        r.rig.pro.replies["status"] = _gone
    r.step(allow_start=gate != "held")
    assert r.run() is None and r.starts() == [] and len(r.pending()) == 1


@pytest.mark.parametrize("pr_facts,diff,entry,reason", [
    ({"fork": True}, None, None, "fork"),
    ({"author": "eve"}, None, None, "author_not_owner"),
    ({}, SECRET, None, "secret_scan"),
    ({}, PROTECTED, None, "protected_paths"),
    ({}, FILE, None, "protected_paths"),
    ({}, PROTECTED, {"approved_sha": OLD}, "protected_paths"),
    ({}, PROTECTED, {"labels": ["queue:approved"]}, "protected_paths"),  # ghc- sets no sha
    ({}, PROTECTED, {"approved_sha": PINNED, "state": "removed"}, "protected_paths"),
])
def test_refusals_build_nothing(tmp_path, pr_facts, diff, entry, reason):
    r = DryRig(tmp_path, [_queued(**entry)] if entry else [])
    r.rig.forge.by_pr[7] = facts(**pr_facts)
    if diff:
        r.git.diffs[PINNED] = diff
    r.request()
    r.step()
    run = r.run()
    assert run["state"] == "done" and run["result"]["verdict"] == "refused"
    assert run["result"]["reason"].split(":")[0] == reason
    assert r.starts() == [] and "push_batch" not in r.git.calls and r.pending() == []
    assert not r.dry.holds_runner("demo")


@pytest.mark.parametrize("pr_facts,entry", [({"draft": True}, None), ({}, {"approved_sha": PINNED})])
def test_draft_and_approved_protected_path_start(tmp_path, pr_facts, entry):
    r = DryRig(tmp_path, [_queued(**entry)] if entry else [])
    r.rig.forge.by_pr[7] = facts(**pr_facts)
    if entry:
        r.git.diffs[PINNED] = PROTECTED
    r.request()
    r.step()
    assert r.run()["state"] == "testing"


def test_moved_head_is_refused_even_when_the_new_head_is_approved(tmp_path):
    r = DryRig(tmp_path, [make_entry(pr=7, head_sha=OLD, author="owner", approved_sha=OLD)])
    r.rig.forge.by_pr[7] = facts(head_sha=OLD)
    r.git.heads[7] = OLD
    r.request()
    r.step()
    assert r.run()["result"]["reason"] == "head_changed" and "open_tree" not in r.git.calls


def test_merge_conflict_refuses(tmp_path):
    r = DryRig(tmp_path)
    r.git.conflict_shas.add(PINNED)
    r.request()
    r.step()
    assert r.run()["result"]["reason"] == "merge_conflict" and r.starts() == []


@pytest.mark.parametrize("fault,reason", [
    ("missing", "no_facts"), ("error", "no_facts"), ("fetch", "git_failed"),
])
def test_bounded_retries(tmp_path, fault, reason):
    r = DryRig(tmp_path)
    if fault == "missing":
        del r.rig.forge.by_pr[7]
    elif fault == "error":
        r.rig.forge.fail = True
    else:
        r.git.heads[7] = OLD
    r.request()
    for tries in (1, 2):
        r.step()
        assert r.run() is None and r.pending()[0]["tries"] == tries
    r.step()
    assert r.run()["result"] == {"verdict": "refused", "reason": reason, "failed_tests": [],
                                 "waived": [], "flaky": []}
    assert r.pending() == [] and r.starts() == []


def test_busy_keeps_the_request_and_counts_nothing(tmp_path):
    r = DryRig(tmp_path)
    r.rig.pro.replies["start"] = {"ok": False, "kind": "busy"}
    r.request()
    for _ in range(4):
        r.step()
        assert r.run() is None and r.pending()[0]["tries"] == 0
    assert [c[0] for c in r.reaper.calls].count("remote") == 4


def test_start_error_refuses_after_the_third(tmp_path):
    r = DryRig(tmp_path)
    r.rig.pro.replies["start"] = {"ok": False, "kind": "error"}
    r.request()
    for tries in (1, 2):
        r.step()
        assert r.run() is None and r.pending()[0]["tries"] == tries
    r.step()
    assert r.run()["result"]["reason"] == "start_refused" and r.pending() == []
    assert r.reaper.remote == {}


def test_unreachable_start_stays_building(tmp_path):
    r = DryRig(tmp_path)
    r.rig.pro.replies["start"] = _gone
    r.request()
    r.step()
    assert r.run()["state"] == "building" and r.dry.holds_runner("demo")


def test_module_does_not_import_dispatch():
    code = "import sys, claudekit.queue.dry_run; sys.exit('claudekit.queue.dispatch' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0
