"""S11b: allow-listed `/queue` PR comments become grants; everyone else is ignored."""
from __future__ import annotations

import json
from pathlib import Path
from typing import List

from claudekit.queue import grants
from claudekit.queue.github_surface import GhApi, GithubSurface
from claudekit.queue.schema_types import Queue
from tests.queue_flow.helpers.dispatch_fakes import FakeRunEnv
from tests.queue_flow.helpers.fakes import NOW, make_entry

SLUG = "o/demo"


def comments(login: str, body: str = "/queue drop") -> str:
    return json.dumps([{"id": 5, "body": body, "user": {"login": login},
                        "html_url": "https://x/c5"}])


def make(tmp_path: Path, run: FakeRunEnv, owners, drops: List[dict]) -> GithubSurface:
    """A surface that already knows PR 1 (cursor 0), so comments 1+ are new, not history."""
    (tmp_path / "gh").mkdir(parents=True, exist_ok=True)
    (tmp_path / "gh" / "demo.json").write_text(
        json.dumps({"prs": {"1": {"last_comment_id": 0}}}), encoding="utf-8")
    return GithubSurface(GhApi(run, {}), tmp_path / "gh", owners, drops.append)


def one_pr() -> Queue:
    queue = Queue("demo")
    queue.entries.append(make_entry(state="queued"))
    return queue


def test_allow_listed_drop_becomes_grant(tmp_path):
    run = FakeRunEnv().on("issues/1/comments", stdout=comments("Owner"))
    drops: List[dict] = []
    log: List[str] = []
    make(tmp_path, run, ["owner"], drops).step("demo", SLUG, one_pr(), NOW, log.append)
    assert len(drops) == 1
    assert drops[0]["verb"] == "drop" and drops[0]["pr"] == 1 and drops[0]["repo"] == "demo"
    assert drops[0]["session_id"] == "ghc-5"
    assert any("comment command drop pr=1" in line for line in log)


def test_retry_maps_to_approve(tmp_path):
    run = FakeRunEnv().on("issues/1/comments", stdout=comments("owner", "/queue retry"))
    drops: List[dict] = []
    make(tmp_path, run, ["owner"], drops).step("demo", SLUG, one_pr(), NOW, lambda m: None)
    assert [d["verb"] for d in drops] == ["approve"]


def test_retry_comment_is_no_approval_for_protected_files(tmp_path):
    run = FakeRunEnv().on("issues/1/comments", stdout=comments("owner", "/queue retry"))
    drops: List[dict] = []
    queue = one_pr()
    make(tmp_path, run, ["owner"], drops).step("demo", SLUG, queue, NOW, lambda m: None)
    grants.apply(queue, drops[0], NOW)
    assert queue.entries[0].approved_sha is None


def test_other_login_no_grant_one_log_line(tmp_path):
    run = FakeRunEnv().on("issues/1/comments", stdout=comments("stranger"))
    drops: List[dict] = []
    log: List[str] = []
    make(tmp_path, run, ["owner"], drops).step("demo", SLUG, one_pr(), NOW, log.append)
    assert drops == []
    assert len([line for line in log if "ignored" in line]) == 1


def test_empty_allow_list_never_lists_comments(tmp_path):
    run = FakeRunEnv().on("issues/1/comments", stdout=comments("owner"))
    drops: List[dict] = []
    make(tmp_path, run, [], drops).step("demo", SLUG, one_pr(), NOW, lambda m: None)
    assert drops == []
    assert not any("--paginate" in argv for argv in run.argvs())


def test_comment_is_acted_on_once(tmp_path):
    run = FakeRunEnv().on("issues/1/comments", stdout=comments("owner"))
    drops: List[dict] = []
    gh = make(tmp_path, run, ["owner"], drops)
    gh.step("demo", SLUG, one_pr(), NOW, lambda m: None)
    gh.step("demo", SLUG, one_pr(), NOW, lambda m: None)
    assert len(drops) == 1
