"""`ship` refuses before any side effect: no push, no PR create, no send."""
from __future__ import annotations

import pytest

from claudekit.queue.ship import ShipOptions, ShipRefused, ship
from tests.queue_flow.helpers.fakes import SHA2
from tests.queue_flow.helpers.ship_fakes import (
    Rig,
    fail,
    good_receipt,
    ok,
    pr_json,
    ship_rig,
)


def refused(rig: Rig, match: str, dry_run: bool = False) -> None:
    with pytest.raises(ShipRefused, match=match):
        ship(rig.vcs, rig.cfg, rig.deps, ShipOptions(dry_run=dry_run))
    assert not rig.sent()


def test_no_receipt(tmp_path):
    refused(ship_rig(tmp_path, with_receipt=False), "no receipt")


def test_stale_receipt_names_the_older_sha(tmp_path):
    rig = ship_rig(tmp_path, with_receipt=False)
    good_receipt(rig, sha=SHA2)
    refused(rig, "stale")


def test_failed_receipt(tmp_path):
    rig = ship_rig(tmp_path, with_receipt=False)
    good_receipt(rig, exit=1)
    refused(rig, "exit 1")


def test_zero_test_receipt(tmp_path):
    rig = ship_rig(tmp_path, with_receipt=False)
    good_receipt(rig, tests_ran=0)
    refused(rig, "no tests ran")


@pytest.mark.parametrize("state", ["MERGED", "CLOSED"])
def test_merged_or_closed_pr_refuses(tmp_path, state):
    rig = ship_rig(tmp_path, prs=[pr_json(number=4, state=state)])
    refused(rig, f"PR #4 is {state.lower()}")


def test_open_pr_wins_over_merged(tmp_path):
    rig = ship_rig(tmp_path, prs=[pr_json(number=4, state="MERGED"), pr_json(number=5)])
    result = ship(rig.vcs, rig.cfg, rig.deps, ShipOptions(dry_run=True))
    assert result.pr == 5


def test_gh_failure_refuses(tmp_path):
    rig = ship_rig(tmp_path)
    rig.run.on("gh", "pr", "list", answer=fail("gh: not logged in"))
    refused(rig, "cannot read pull requests")


def test_gh_invalid_json_refuses(tmp_path):
    rig = ship_rig(tmp_path)
    rig.run.on("gh", "pr", "list", answer=ok("not json"))
    refused(rig, "invalid JSON")


def test_trunk_branch_refuses(tmp_path):
    refused(ship_rig(tmp_path, branch="main"), "trunk")


def test_detached_head_refuses(tmp_path):
    refused(ship_rig(tmp_path, branch="HEAD"), "detached")


def test_dirty_tree_refuses(tmp_path):
    refused(ship_rig(tmp_path, dirty=" M a.py\n"), "uncommitted")


def test_repo_not_configured_refuses(tmp_path):
    refused(ship_rig(tmp_path, origin="git@example.invalid:acme/other.git"), "not in the queue")


def test_no_origin_refuses(tmp_path):
    refused(ship_rig(tmp_path, origin=""), "not in the queue")


def test_pro_without_air_host_refuses_before_push(tmp_path):
    refused(ship_rig(tmp_path, role="pro", air_host=None), "air_host")


def test_bad_work_id_env_falls_back_and_bad_option_is_ignored(tmp_path):
    rig = ship_rig(tmp_path, env={"CK_WORK_ID": "bad id"})
    result = ship(rig.vcs, rig.cfg, rig.deps, ShipOptions(work_id="x y", dry_run=True))
    assert result.dry_run and not rig.sent()


def test_pr_head_differs_after_push_refuses_before_enqueue(tmp_path):
    rig = ship_rig(tmp_path, prs=[pr_json(sha=SHA2)])
    with pytest.raises(ShipRefused, match="pushed, but PR #7 head"):
        ship(rig.vcs, rig.cfg, rig.deps, ShipOptions())
    assert rig.run.count("ssh") == 0
    assert not rig.cfg.inbox_dir.exists()
