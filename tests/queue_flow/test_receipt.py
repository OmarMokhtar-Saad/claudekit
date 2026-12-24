"""Receipts: test counting, the written file, the one judge rule, and gh parsing in ship_vcs."""
from __future__ import annotations

import json
import os
import stat
from datetime import timedelta
from pathlib import Path
from typing import Optional

import pytest

from claudekit.queue import receipt
from claudekit.queue.docs_glob import DocsDiff
from claudekit.queue.ship_vcs import PrInfo, Vcs, VcsError, parse_pr
from tests.queue_flow.helpers.fakes import SHA2
from tests.queue_flow.helpers.ship_fakes import NOW, SHA, FakeRun, FixedClock, fail, ok

BLOB = "c" * 40
DOCS_ONLY = DocsDiff(False, None)


class StepClock:
    def __init__(self, step: float) -> None:
        self.moment = NOW
        self.step = step

    def __call__(self):
        self.moment += timedelta(seconds=self.step)
        return self.moment


def rig(tmp_path: Path, dirty: str = "", test: Optional[object] = None):
    common = tmp_path / "common"
    run = FakeRun()
    run.on("git", "rev-parse", "HEAD", answer=ok(SHA + "\n"))
    run.on("git", "rev-parse", "HEAD:CLAUDE.md", answer=ok(BLOB + "\n"))
    run.on("git", "rev-parse", "--git-common-dir", answer=ok(str(common) + "\n"))
    run.on("git", "status", answer=ok(dirty))
    if test is not None:
        run.on("pytest", answer=test)  # type: ignore[arg-type]
    return run, Vcs(run, tmp_path), common


def write_raw(common: Path, sha: str, text: str) -> None:
    folder = receipt.receipts_dir(common)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{sha}.json").write_text(text, encoding="utf-8")


def good(**kw) -> receipt.Receipt:
    fields = dict(sha=SHA, scope="full", cmd="pytest -q", exit=0, duration_s=1.0, tests_ran=5,
                  rules_sha=BLOB, at="2026-12-20T12:00:00Z")
    fields.update(kw)
    return receipt.Receipt(**fields)  # type: ignore[arg-type]


@pytest.mark.parametrize("text,want", [
    ("5 passed, 1 skipped in 0.3s", 5), ("2 failed, 3 passed in 1s", 5),
    ("Ran 7 tests in 0.01s", 7), ("Ran 1 test in 0.01s", 1), ("# tests 4\n# pass 4", 4), ("", 0),
])
def test_count_tests(text, want):
    assert receipt.count_tests(text) == want


def test_run_receipt_writes_exact_file(tmp_path):
    run, vcs, common = rig(tmp_path, test=ok("5 passed in 1s"))
    rec = receipt.run_receipt(vcs, run, StepClock(2), "full", "pytest -q", 60.0)
    path = receipt.receipts_dir(common) / f"{SHA}.json"
    assert json.loads(path.read_text()) == {
        "sha": SHA, "scope": "full", "cmd": "pytest -q", "exit": 0, "duration_s": 2.0,
        "tests_ran": 5, "rules_sha": BLOB, "at": "2026-12-20T12:00:06Z"}
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(path.parent).st_mode) == 0o700
    assert receipt.load(common, SHA) == rec
    assert ["pytest", "-q"] in run.argvs()


def test_cmd_is_split_not_shelled(tmp_path):
    run, vcs, _ = rig(tmp_path, test=ok("1 passed"))
    receipt.run_receipt(vcs, run, FixedClock(), "affected", "pytest -q", 60.0)
    assert ["pytest", "-q"] in run.argvs()
    assert not any(argv[:1] in (["sh"], ["bash"]) for argv in run.argvs())


def test_dirty_tree_refuses_and_writes_nothing(tmp_path):
    run, vcs, common = rig(tmp_path, dirty=" M a.py\n", test=ok("1 passed"))
    with pytest.raises(ValueError):
        receipt.run_receipt(vcs, run, FixedClock(), "full", "pytest -q", 60.0)
    assert not receipt.receipts_dir(common).exists()
    assert run.count("pytest") == 0


@pytest.mark.parametrize("scope,cmd", [("bogus", "pytest"), ("full", ""), ("affected", "  ")])
def test_bad_arguments_refuse(tmp_path, scope, cmd):
    run, vcs, common = rig(tmp_path)
    with pytest.raises(ValueError):
        receipt.run_receipt(vcs, run, FixedClock(), scope, cmd, 60.0)
    assert not receipt.receipts_dir(common).exists()


def test_failing_command_still_writes_receipt(tmp_path):
    run, vcs, common = rig(tmp_path, test=fail("1 failed", 1))
    rec = receipt.run_receipt(vcs, run, FixedClock(), "full", "pytest -q", 60.0)
    assert rec.exit == 1
    assert receipt.load(common, SHA) == rec
    assert not receipt.judge(rec, SHA, None).ok


def test_scope_none_runs_nothing(tmp_path):
    run, vcs, common = rig(tmp_path)
    rec = receipt.run_receipt(vcs, run, FixedClock(), "none", "", 60.0)
    assert (rec.exit, rec.tests_ran, rec.scope) == (0, 0, "none")
    assert receipt.load(common, SHA) is not None
    assert receipt.judge(rec, SHA, None, changed=DOCS_ONLY).ok


def test_judge_table(tmp_path):
    assert receipt.judge(good(), SHA, None).ok
    assert receipt.judge(good(scope="none", tests_ran=0), SHA, None, changed=DOCS_ONLY).ok
    assert receipt.judge(None, SHA, None).reason == "no receipt for aaaaaaa"
    stale = receipt.judge(None, SHA, SHA2).reason
    assert "newest receipt is for bbbbbbb" in stale and "stale" in stale
    assert receipt.judge(good(sha=SHA2), SHA, None).reason == "receipt is for another commit"
    assert "exit 1" in receipt.judge(good(exit=1), SHA, None).reason
    for scope in ("affected", "full"):
        assert receipt.judge(good(scope=scope, tests_ran=0), SHA, None).reason == "no tests ran"


def test_newest_other_names_stale_receipt(tmp_path):
    common = tmp_path / "common"
    assert receipt.newest_other(common, SHA) is None
    write_raw(common, SHA2, json.dumps(good(sha=SHA2).__dict__))
    assert receipt.newest_other(common, SHA) == SHA2
    assert receipt.newest_other(common, SHA2) is None
    assert receipt.load(common, SHA) is None


def test_wrong_sha_content_in_right_file_name(tmp_path):
    common = tmp_path / "common"
    write_raw(common, SHA, json.dumps(good(sha=SHA2).__dict__))
    rec = receipt.load(common, SHA)
    assert rec is not None and not receipt.judge(rec, SHA, None).ok


@pytest.mark.parametrize("text", ["{not json", "[]", "{}", json.dumps({**good().__dict__, "exit": "0"}),
                                  json.dumps({**good().__dict__, "scope": "x"})])
def test_corrupt_receipt_is_none(tmp_path, text):
    write_raw(tmp_path, SHA, text)
    assert receipt.load(tmp_path, SHA) is None


def pr(**kw):
    fields = {"number": 7, "state": "OPEN", "headRefOid": SHA, "title": "t",
              "author": {"login": "octo"}, "baseRefName": "main"}
    fields.update(kw)
    return fields


def test_parse_pr_maps_fields():
    assert parse_pr(pr()) == PrInfo(7, "open", SHA, "t", "octo", "main")
    assert parse_pr(pr(author="plain")).author == "plain"
    assert parse_pr(pr(author=None)).author is None
    assert parse_pr(pr(author={"name": "x"})).author is None
    assert parse_pr(pr(state="MERGED")).state == "merged"


@pytest.mark.parametrize("bad", [[1], {"state": "OPEN"}, pr(number=True), pr(headRefOid=None)])
def test_parse_pr_rejects(bad):
    with pytest.raises(VcsError):
        parse_pr(bad)


def test_pr_list_fails_closed(tmp_path):
    run = FakeRun().on("gh", answer=ok(json.dumps([pr()])))
    assert Vcs(run, tmp_path).pr_list("feat/x")[0].number == 7
    assert "--force" not in run.argvs()[0]
    for answer in (fail("denied"), ok("nope"), ok("{}"), ok("[{}]")):
        with pytest.raises(VcsError):
            Vcs(FakeRun().on("gh", answer=answer), tmp_path).pr_list("feat/x")


@pytest.mark.parametrize("name", ["-x", "a b", "a;b", "", "x" * 201])
def test_branch_validated_before_argv(tmp_path, name):
    run = FakeRun()
    with pytest.raises(VcsError):
        Vcs(run, tmp_path).push(name)
    assert run.calls == []


def test_vcs_push_and_relative_common_dir(tmp_path):
    run = FakeRun().on("git", "push", answer=ok()).on("git", "rev-parse", answer=ok(".git\n"))
    vcs = Vcs(run, tmp_path)
    vcs.push("feat/x")
    assert run.argvs()[0] == ["git", "push", "--set-upstream", "origin", "feat/x"]
    assert vcs.common_dir() == (tmp_path / ".git").resolve()
