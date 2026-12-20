"""``ck queue dispatch --dry-run`` end to end over a real git clone and a facts fixture."""
from __future__ import annotations

import json
from pathlib import Path

from tests.queue_flow.helpers.board_fixture import run_ck
from tests.queue_flow.helpers.dispatch_fakes import FixedClock, seed_queue
from tests.queue_flow.helpers.fakes import make_entry
from tests.queue_flow.helpers.gitfix import GitFix

DRAFT, FORK = 14, 15


def _rig(tmp_path: Path):
    fix = GitFix(tmp_path)
    heads = {n: fix.make_pr(n, {f"f{n}.txt": f"{n}\n"}) for n in (11, 12, 13, 14, 15)}
    entries = [make_entry(pr=n, work_id=f"w{n}", head_sha=h, state="ready",
                          ready_at=f"2026-12-20T12:0{n - 10}:00Z") for n, h in heads.items()]
    state = tmp_path / "state"
    seed_queue(state, "claudekit", entries, FixedClock())
    prs = {str(n): {"state": "open", "author": "owner", "head_sha": h, "draft": n == DRAFT,
                    "fork": n == FORK} for n, h in heads.items()}
    (state / ".facts.json").write_text(json.dumps(
        {"owner_login": "owner", "clone": "../clone", "prs": prs}), encoding="utf-8")
    return fix, state, heads


def _tree(root: Path):
    return sorted((str(p), p.read_bytes()) for p in root.rglob("*") if p.is_file())


def test_dry_run_plans_the_batch_and_writes_nothing(tmp_path):
    fix, state, heads = _rig(tmp_path)
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    (inbox / "pending.json").write_text("{}", encoding="utf-8")
    before, refs = _tree(state), fix.origin_refs()
    out = run_ck(tmp_path, "dispatch", "--dry-run", "--root", str(state))
    assert out.returncode == 0, out.stderr
    plan = json.loads(out.stdout)
    assert plan["batch"]["members"] == [{"pr": n, "head_sha": heads[n]} for n in (11, 12, 13)]
    assert plan["excluded"] == [{"pr": 14, "reason": "draft"}, {"pr": 15, "reason": "fork"}]
    assert plan["conflicts"] == [] and plan["base_sha"] == fix.trunk_sha()
    assert _tree(state) == before and fix.origin_refs() == refs
    assert "queue/batch-" not in fix.origin_refs()
    assert (inbox / "pending.json").exists()


def test_two_repos_without_repo_exits_2(tmp_path):
    _fix, state, _heads = _rig(tmp_path)
    seed_queue(state, "other", [], FixedClock())
    out = run_ck(tmp_path, "dispatch", "--dry-run", "--root", str(state))
    assert out.returncode == 2 and "--repo" in out.stderr


def test_board_still_renders_with_the_dot_fixture(tmp_path):
    _fix, state, _heads = _rig(tmp_path)
    out = run_ck(tmp_path, "board", "--root", str(state))
    assert out.returncode == 0 and out.stdout.startswith("<!doctype html>")
    assert 'id="repo-claudekit"' in out.stdout and 'id="repo-.facts"' not in out.stdout
