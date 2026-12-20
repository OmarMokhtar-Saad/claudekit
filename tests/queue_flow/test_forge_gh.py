from __future__ import annotations

import json

import pytest

from claudekit.queue.dispatch_ports import ForgeError, scrub_env
from claudekit.queue.forge_gh import GhForge
from tests.queue_flow.helpers.dispatch_fakes import FakeRunEnv

TOKEN = "ghp_secrettoken"


def item(n, **kw):
    base = {"number": n, "isDraft": False, "isCrossRepository": False,
            "author": {"login": "owner"}, "headRefOid": "a" * 40, "baseRefName": "main",
            "labels": [{"name": "x"}]}
    base.update(kw)
    return base


def make(run):
    return GhForge(run, scrub_env(TOKEN, {"PATH": "/bin", "HOME": "/h", "SECRET": "no"}))


def test_one_list_call_for_45_prs_and_token_only_in_env():
    run = FakeRunEnv().on("pr list", json.dumps([item(n) for n in range(1, 46)]))
    got = make(run).facts("o/r", list(range(1, 46)))
    assert len(got) == 45 and got[1].author == "owner" and got[1].labels == ("x",)
    argvs = run.argvs()
    assert len(argvs) == 1 and "--limit" in argvs[0] and argvs[0][argvs[0].index("--limit") + 1] == "200"
    assert all(TOKEN not in a for a in argvs[0]) and argvs[0][0] == "gh"
    env = run.calls[0][3]
    assert env["GH_TOKEN"] == TOKEN and "SECRET" not in env and env["GIT_TERMINAL_PROMPT"] == "0"


def test_truncated_list_fails_closed():
    run = FakeRunEnv().on("pr list", json.dumps([item(n) for n in range(200)]))
    with pytest.raises(ForgeError, match="pr_list_truncated"):
        make(run).facts("o/r", [1, 999])
    assert not any("pr view" in " ".join(a) for a in run.argvs())


def test_absent_pr_gets_one_view():
    view = dict(item(7), state="MERGED")
    run = FakeRunEnv().on("pr list", json.dumps([item(1)])).on("pr view", json.dumps(view))
    got = make(run).facts("o/r", [1, 7])
    assert got[7].state == "merged" and got[1].state == "open"
    assert sum("pr view" in " ".join(a) for a in run.argvs()) == 1


def test_gh_failure_and_bad_json():
    with pytest.raises(ForgeError, match="gh_failed"):
        make(FakeRunEnv().on("pr list", code=1)).facts("o/r", [1])
    with pytest.raises(ForgeError, match="bad_json"):
        make(FakeRunEnv().on("pr list", "not json")).facts("o/r", [1])


def ev(actor, at, eid=1, label="hotfix"):
    return {"event": "labeled", "id": eid, "created_at": at, "label": {"name": label},
            "actor": {"login": actor}}


def pages(*pgs):
    return "".join(json.dumps(p) for p in pgs)


def test_label_actor_latest_across_two_pages():
    page1 = [ev("stranger", "2026-12-01T00:00:00Z", 1), {"event": "closed"}]
    page2 = [ev("owner", "2026-12-02T00:00:00Z", 2), ev("x", "2026-12-03T00:00:00Z", 3, "docs")]
    run = FakeRunEnv().on("events", pages(page1, page2))
    assert make(run).label_actor("o/r", 5, "hotfix") == "owner"
    argv = run.argvs()[0]
    assert "--paginate" in argv and "--slurp" not in argv


def test_label_actor_stranger_after_owner_and_none():
    out = pages([ev("owner", "2026-12-01T00:00:00Z", 1), ev("stranger", "2026-12-02T00:00:00Z", 2)])
    assert make(FakeRunEnv().on("events", out)).label_actor("o/r", 5, "hotfix") == "stranger"
    assert make(FakeRunEnv().on("events", "[]")).label_actor("o/r", 5, "hotfix") is None


def test_malformed_events_raise():
    with pytest.raises(ForgeError):
        make(FakeRunEnv().on("events", "[{ broken")).label_actor("o/r", 5, "hotfix")
    with pytest.raises(ForgeError):
        make(FakeRunEnv().on("events", '{"not": "a list"}')).label_actor("o/r", 5, "hotfix")
