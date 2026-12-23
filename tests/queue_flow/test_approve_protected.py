"""`/queue approve` releases a PR held for protected paths, for the approved commit only."""
from __future__ import annotations

from dataclasses import replace

import pytest

from claudekit.cli.queue.dispatch import _deps
from claudekit.queue import batch as bt
from claudekit.queue import eligibility as el
from claudekit.queue import grants
from claudekit.queue.dispatch import Dispatcher
from claudekit.queue.dispatch_ports import DiffInfo
from tests.queue_flow.helpers.dispatch_fakes import Rig, facts
from tests.queue_flow.helpers.fakes import NOW, SHA, SHA2, enqueue_payload, make_entry

READY_AT = "2026-12-20T11:00:00Z"
PROTECTED = DiffInfo(paths=(".claude/hooks/x.sh",), lines=3, files=1)
SECRET = DiffInfo(paths=("s.py",), lines=1, files=1, text=(
    'diff --git a/s.py b/s.py\n+++ b/s.py\n@@ -0,0 +1 @@\n'
    "+api_key = \"Zk3Xv9Qm7Lp2" + "Rt8Wy4Hn6Bc1Dg5Fj0Sa\"\n"))
RULES = el.Rules(owner_login="owner", max_diff_lines=100)


def approve_payload(pr=1, session_id="sess-1", verb="approve"):
    return {"verb": verb, "repo": "demo", "pr": pr, "prompt_sha256": "ab" * 32,
            "session_id": session_id, "work_id": None}


def judge(entry, diff, labels=()):
    return el.evaluate(entry, facts(head_sha=entry.head_sha, labels=labels), "main", RULES,
                       el.Heavy(diff))


def test_approval_passes_protected_paths_for_that_commit_only():
    assert judge(make_entry(), PROTECTED) == "protected_paths"
    assert judge(make_entry(approved_sha=SHA), PROTECTED) is None
    assert judge(make_entry(approved_sha=SHA2), PROTECTED) == "protected_paths"


def test_approval_does_not_pass_the_other_diff_checks():
    approved = make_entry(approved_sha=SHA)
    big = DiffInfo(paths=PROTECTED.paths, lines=101, files=1)
    assert judge(approved, big) == "diff_too_large"
    assert el.reason_code(judge(approved, SECRET) or "") == "secret_scan"


def test_github_label_is_not_an_approval():
    entry = make_entry(labels=[grants.APPROVED_LABEL])
    assert judge(entry, PROTECTED, (grants.APPROVED_LABEL,)) == "protected_paths"


def change_head(rig, diff):
    """The owner's PR gets commit SHA2, on the forge and through a real inbox enqueue."""
    rig.git.heads[1], rig.git.diffs[SHA2] = SHA2, diff
    rig.forge.by_pr[1] = facts(head_sha=SHA2)
    rig.inbox.drop("enqueue", enqueue_payload(1, SHA2))


def entry_of(rig):
    return rig.queue().entries[0]


@pytest.mark.parametrize("diff", [PROTECTED, SECRET], ids=["protected", "secret"])
def test_ready_pr_with_a_bad_new_commit_is_not_batched(tmp_path, diff):
    rig = Rig(tmp_path, [make_entry(state="ready", ready_at=READY_AT)])
    change_head(rig, diff)
    assert rig.tick().started is None
    assert entry_of(rig).state == "queued" and rig.queue().batches == []


def test_ready_pr_with_a_clean_new_commit_is_checked_then_batched(tmp_path):
    rig = Rig(tmp_path, [make_entry(state="ready", ready_at=READY_AT)])
    change_head(rig, DiffInfo())
    assert rig.tick().started
    assert "diff" in rig.git.calls
    assert entry_of(rig).recheck is False and entry_of(rig).state == "testing"


@pytest.mark.parametrize("diff", [PROTECTED, SECRET], ids=["protected", "secret"])
def test_would_land_member_with_a_bad_new_commit_is_held_after_stale(tmp_path, diff):
    rig = Rig(tmp_path, [make_entry(state="ready", ready_at=READY_AT)])
    assert rig.tick().started
    with rig.store.transaction("demo") as queue:
        bt.apply_green(queue, queue.batches[0], NOW)
    change_head(rig, diff)
    rig.tick()
    member = entry_of(rig)
    assert (member.state, member.recheck, bool(member.batch_id)) == ("ready", True, True)
    with rig.store.transaction("demo") as queue:
        bt.apply_stale(queue, queue.batches[0], NOW, "stale")
    rig.tick()
    assert entry_of(rig).state == "queued" and len(rig.queue().batches) == 1


def test_pr_freed_by_a_lost_runner_waits_for_its_check(tmp_path):
    """Freed after the judge phase: the same tick must not batch the unchecked commit."""
    rig = Rig(tmp_path, [make_entry(state="ready", ready_at=READY_AT)])
    assert rig.tick().started
    change_head(rig, PROTECTED)
    rig.pro.replies["status"] = {"ok": True, "verb": "status", "kind": "mismatch"}
    report = rig.tick()
    assert (report.outcome, report.started) == ("lost", None)
    freed = entry_of(rig)
    assert (freed.state, freed.recheck, freed.batch_id) == ("ready", True, None)
    assert rig.tick().started is None
    assert entry_of(rig).state == "queued" and len(rig.queue().batches) == 1


def test_unchecked_entry_neither_waits_nor_lingers(tmp_path):
    rig = Rig(tmp_path, [make_entry(state="ready", ready_at=READY_AT, recheck=True)])
    assert bt.select(rig.queue(), (), 5) == []
    assert bt.should_linger(rig.queue(), (), 5, 10 ** 6, NOW) is False


def real_dispatcher(tmp_path, rig):
    """The dispatcher that the CLI builds, over the rig's fakes."""
    deps = _deps(rig.cfg, tmp_path / "inbox", rig.store, rig.forge, {}, rig.pro)
    return Dispatcher(replace(rig.disp.d, handlers=deps.handlers))


def test_typed_approve_releases_the_pr_through_the_real_wiring(tmp_path):
    rig = Rig(tmp_path, [make_entry()])
    rig.pause()
    rig.git.diffs[SHA] = PROTECTED
    disp = real_dispatcher(tmp_path, rig)
    disp.tick("demo")
    assert entry_of(rig).failure_reason == "protected_paths"
    rig.inbox.drop("grant", approve_payload())
    disp.tick("demo")
    assert entry_of(rig).state == "ready" and entry_of(rig).failure_reason is None
    log = (rig.cfg.state_dir / "grants.log").read_text(encoding="utf-8").splitlines()
    assert len(log) == 1 and '"verb": "approve"' in log[0]
    change_head(rig, PROTECTED)
    disp.tick("demo")
    assert entry_of(rig).state == "queued"


def test_comment_approve_does_not_release_the_pr(tmp_path):
    rig = Rig(tmp_path, [make_entry()])
    rig.git.diffs[SHA] = PROTECTED
    rig.inbox.drop("grant", approve_payload(session_id="ghc-5"))
    real_dispatcher(tmp_path, rig).tick("demo")
    assert entry_of(rig).state == "queued" and entry_of(rig).approved_sha is None
