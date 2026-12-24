"""`--scope none`: only a docs-only diff passes (`Vcs.docs_diff` on real git, then `judge`)."""
from __future__ import annotations

from pathlib import Path

import pytest

from claudekit.queue import receipt
from claudekit.queue.dispatch_ports import subprocess_run
from claudekit.queue.docs_glob import DocsDiff
from claudekit.queue.ship import ShipOptions, ShipRefused, ship
from claudekit.queue.ship_vcs import Vcs, VcsError
from tests.queue_flow.helpers.gitfix import GitFix
from tests.queue_flow.helpers.ship_fakes import (
    SHA,
    fail,
    good_receipt,
    ok,
    pr_json,
    ship_rig,
)


def vcs_at(fix: GitFix, cwd: Path) -> Vcs:
    return Vcs(lambda argv, where, timeout, _stdin:
               subprocess_run(argv, where, timeout, fix.env, None), cwd)


def on_branch(fix: GitFix, name: str) -> None:
    fix.git("checkout", "-q", "-b", "work", cwd=fix.clone)
    fix.commit({name: "changed\n"})


@pytest.mark.parametrize("name", ["docs/a.md", "docs/deep/b.md", "changelog.d/x.md",
                                  "README.md", "CHANGELOG.md"])
def test_docs_paths(tmp_path, name):
    fix = GitFix(tmp_path)
    on_branch(fix, name)
    assert vcs_at(fix, fix.clone).docs_diff("origin/main") == DocsDiff(False, None)


@pytest.mark.parametrize("name", [".claude/commands/ship.md", "src/x.md", "CLAUDE.md",
                                  "AGENTS.md", "tests/a.py", "sub/README.md"])
def test_non_docs_paths(tmp_path, name):
    fix = GitFix(tmp_path)
    on_branch(fix, name)
    assert vcs_at(fix, fix.clone).docs_diff("origin/main") == DocsDiff(False, name)


def test_no_change_is_empty(tmp_path):
    fix = GitFix(tmp_path)
    assert vcs_at(fix, fix.clone).docs_diff("origin/main") == DocsDiff(True, None)


@pytest.mark.parametrize("relative", ["false", "true"])
def test_subdirectory_cwd_sees_the_whole_tree(tmp_path, relative):
    fix = GitFix(tmp_path)
    on_branch(fix, "src/b.py")
    fix.git("config", "diff.relative", relative, cwd=fix.clone)
    (fix.clone / "docs").mkdir()
    diff = vcs_at(fix, fix.clone / "docs").docs_diff("origin/main")
    assert diff == DocsDiff(False, "src/b.py")


def test_failing_git_raises(tmp_path):
    fix = GitFix(tmp_path)
    with pytest.raises(VcsError):
        vcs_at(fix, fix.clone).docs_diff("origin/nope")


def rec(scope: str) -> receipt.Receipt:
    return receipt.Receipt(sha=SHA, scope=scope, cmd="", exit=0, duration_s=0.0,
                           tests_ran=0 if scope == "none" else 1, rules_sha="",
                           at="2026-12-20T12:00:00Z")


@pytest.mark.parametrize("changed,reason", [
    (DocsDiff(False, None), "ok"),
    (DocsDiff(False, "src/b.py"), "scope none needs a docs-only diff (src/b.py)"),
    (DocsDiff(True, None), "scope none: empty diff"),
    (None, "scope none: cannot list changed files"),
])
def test_judge_scope_none(changed, reason):
    verdict = receipt.judge(rec("none"), SHA, None, changed=changed)
    assert (verdict.ok, verdict.reason) == (reason == "ok", reason)


def test_judge_scope_none_default_refuses():
    assert not receipt.judge(rec("none"), SHA, None).ok


def test_judge_affected_ignores_changed():
    assert receipt.judge(rec("affected"), SHA, None, changed=DocsDiff(False, "src/b.py")).ok


def none_rig(tmp_path, names: str):
    """A ship rig holding a scope-none receipt; git answers the two diff calls."""
    rig = ship_rig(tmp_path, prs=[pr_json()], with_receipt=False)
    good_receipt(rig, scope="none", cmd="", tests_ran=0)
    rig.run.on("git", "diff", "--quiet", answer=fail("", 1))
    rig.run.on("git", "diff", "--name-only", answer=ok(names))
    return rig


def test_ship_docs_only_diff_against_trunk(tmp_path):
    rig = none_rig(tmp_path, "")
    ship(rig.vcs, rig.cfg, rig.deps, ShipOptions())
    diffs = [a for a in rig.run.argvs() if a[:2] == ["git", "diff"]]
    assert len(diffs) == 2 and all("origin/main...HEAD" in a for a in diffs)
    assert rig.run.count("git", "push") == 1


def test_ship_refuses_non_docs_diff(tmp_path):
    rig = none_rig(tmp_path, "src/b.py\0")
    with pytest.raises(ShipRefused, match="src/b.py"):
        ship(rig.vcs, rig.cfg, rig.deps, ShipOptions())
    assert not rig.sent()
