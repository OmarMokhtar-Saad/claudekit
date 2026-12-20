"""`ship` happy paths: call order, the exact payload, work id precedence, both transports."""
from __future__ import annotations

import json
import re

import pytest

from claudekit.queue.sessions import SessionRecord, SessionStore
from claudekit.queue.ship import ShipOptions, ShipRefused, branch_work_id, ship
from tests.queue_flow.helpers.ship_fakes import (
    SHA,
    FixedClock,
    Rig,
    fail,
    pr_json,
    ship_rig,
)

GENERATED = re.compile(r"^w-\d{8}-[0-9a-f]{6}$")


def go(rig: Rig, **kw) -> dict:
    result = ship(rig.vcs, rig.cfg, rig.deps, ShipOptions(**kw))
    assert result.payload is not None
    return result.payload


def test_no_pr_pushes_creates_lists_then_sends(tmp_path):
    rig = ship_rig(tmp_path, role="pro")
    go(rig)
    order = [a[:3] for a in rig.run.argvs() if a[:2] in (["git", "push"], ["gh", "pr"])
             or a[0] == "ssh"]
    assert [tuple(n) for n in order] == [("gh", "pr", "list"), ("git", "push", "--set-upstream"),
                                             ("gh", "pr", "create"), ("gh", "pr", "list"),
                                             ("ssh", "-o", "BatchMode=yes")]
    create = next(a for a in rig.run.argvs() if a[:3] == ["gh", "pr", "create"])
    assert "--fill" in create


def test_existing_open_pr_is_not_recreated(tmp_path):
    rig = ship_rig(tmp_path, prs=[pr_json()])
    go(rig)
    assert rig.run.count("gh", "pr", "create") == 0
    assert rig.run.count("git", "push") == 1


def test_payload_is_exact_and_taken_from_the_pr(tmp_path):
    rig = ship_rig(tmp_path, prs=[pr_json(number=9, title="Fix it")])
    assert go(rig, work_id="w-1") == {
        "repo": "demo", "pr": 9, "head_sha": SHA, "machine": "air", "work_id": "w-1",
        "title": "Fix it", "author": "someone", "base": "main"}


def test_air_drops_one_valid_enqueue_file(tmp_path):
    rig = ship_rig(tmp_path, prs=[pr_json()])
    payload = go(rig)
    files = sorted(rig.cfg.inbox_dir.glob("*.json"))
    assert len(files) == 1
    assert json.loads(files[0].read_text()) == {"kind": "enqueue", "payload": payload}
    assert rig.run.count("ssh") == 0


def test_pro_sends_payload_on_stdin_only(tmp_path):
    rig = ship_rig(tmp_path, role="pro", prs=[pr_json()])
    payload = go(rig)
    sends = [c for c in rig.run.calls if c[0][0] == "ssh"]
    assert len(sends) == 1
    argv, _cwd, _timeout, stdin = sends[0]
    assert argv == ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                    "air.example.invalid", "ck", "queue", "enqueue", "--json", "-"]
    assert stdin is not None and json.loads(stdin.decode()) == payload
    assert "Fix" not in " ".join(argv) and payload["title"] not in argv


def test_dry_run_runs_checks_but_no_side_effects(tmp_path):
    rig = ship_rig(tmp_path, role="pro")
    result = ship(rig.vcs, rig.cfg, rig.deps, ShipOptions(dry_run=True))
    assert result.dry_run and result.payload is None and not rig.sent()
    assert "enqueue" in result.steps


def test_ssh_failure_says_pushed_and_pr_open_and_rerun_resends(tmp_path):
    rig = ship_rig(tmp_path, role="pro")
    rig.run.on("ssh", answer=fail("no route"))
    with pytest.raises(ShipRefused, match=r"pushed, PR #7 is open, enqueue failed"):
        ship(rig.vcs, rig.cfg, rig.deps, ShipOptions())
    rig.run.on("ssh", answer=ship_rig(tmp_path / "x").run.script[("ssh",)])
    ship(rig.vcs, rig.cfg, rig.deps, ShipOptions())
    assert rig.run.count("gh", "pr", "create") == 1
    assert rig.run.count("ssh") == 2


def test_no_force_flag_anywhere(tmp_path):
    rig = ship_rig(tmp_path)
    go(rig)
    assert not any("--force" in a or "-f" in a for a in rig.run.argvs())


@pytest.mark.parametrize("branch,want", [
    ("feat/w-20261220-abcdef", "w-20261220-abcdef"),
    ("feat/w-20261220-abcdef-fix", "w-20261220-abcdef"),
    ("feat/demo", None), ("xw-20261220-abcdef", None), ("w-2026-abcdef", None),
])
def test_branch_work_id_table(branch, want):
    assert branch_work_id(branch) == want


def _session(rig: Rig, repo: str, work_id: str) -> None:
    assert rig.deps.sessions_root is not None
    SessionStore(rig.deps.sessions_root, FixedClock()).save(
        "sess1", SessionRecord(work_id=work_id, repo=repo, machine="air", started="t"))


def test_work_id_precedence(tmp_path):
    env = {"CK_WORK_ID": "w-env", "CLAUDE_CODE_SESSION_ID": "sess1"}
    rig = ship_rig(tmp_path, branch="feat/w-20261220-abcdef", env=env, prs=[pr_json()])
    _session(rig, "demo", "w-session")
    assert go(rig, work_id="w-opt")["work_id"] == "w-opt"
    assert go(rig)["work_id"] == "w-env"
    del rig.deps.env["CK_WORK_ID"]  # type: ignore[attr-defined]
    assert go(rig)["work_id"] == "w-20261220-abcdef"


def test_session_record_used_when_same_repo_only(tmp_path):
    env = {"CLAUDE_CODE_SESSION_ID": "sess1"}
    rig = ship_rig(tmp_path, env=env, prs=[pr_json()])
    _session(rig, "demo", "w-session")
    assert go(rig)["work_id"] == "w-session"
    _session(rig, "other", "w-other")
    assert GENERATED.match(go(rig)["work_id"])


def test_generated_work_id_and_adopt_untouched(tmp_path):
    rig = ship_rig(tmp_path, prs=[pr_json()])
    assert go(rig)["work_id"] == "w-20261220-abc123"
    assert rig.deps.sessions_root is not None and not (rig.deps.sessions_root / "adopt").exists()
