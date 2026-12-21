"""S11b review fixes: first-sight cursor, saved grants, failure bound, marker author."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, List

import pytest

from claudekit.queue.github_surface import MARKER, GhApi, GithubSurface
from claudekit.queue.schema_types import Queue
from tests.queue_flow.helpers.dispatch_fakes import FakeRunEnv
from tests.queue_flow.helpers.fakes import NOW, make_entry
from tests.queue_flow.test_github_surface import batch, joined, queue_of

SLUG = "o/demo"


def page(*items: dict) -> str:
    return json.dumps(list(items))


def cmd(cid: int, body: str = "/queue drop", login: str = "owner") -> dict:
    return {"id": cid, "body": body, "user": {"login": login}, "html_url": f"https://x/c{cid}"}


def make(tmp_path: Path, run: Any, drops: List[dict]) -> GithubSurface:
    return GithubSurface(GhApi(run, {}), tmp_path / "gh", ["owner"], drops.append)


def state(tmp_path: Path) -> dict:
    return json.loads((tmp_path / "gh" / "demo.json").read_text(encoding="utf-8"))


def two_prs() -> Queue:
    queue = Queue("demo")
    queue.entries.extend([make_entry(pr=1, state="queued"),
                          make_entry(pr=2, state="queued", head_sha="b" * 40)])
    return queue


def test_m1_old_comments_are_not_replayed_at_first_sight(tmp_path):
    run = FakeRunEnv().on("issues/1/comments", stdout=page(cmd(5)))
    drops: List[dict] = []
    gh = make(tmp_path, run, drops)
    gh.step("demo", SLUG, queue_of(make_entry(state="queued")), NOW, lambda m: None)
    assert drops == [] and state(tmp_path)["prs"]["1"]["last_comment_id"] == 5
    run._rules.clear()
    run.on("issues/1/comments", stdout=page(cmd(5), cmd(6, "/queue retry")))
    gh.step("demo", SLUG, queue_of(make_entry(state="queued")), NOW, lambda m: None)
    assert [d["verb"] for d in drops] == ["approve"]


class FlakyRun:
    """Fake gh that raises on PR 2's comment read while ``boom`` is set."""

    def __init__(self, inner: FakeRunEnv) -> None:
        self.inner, self.boom = inner, True

    def __call__(self, argv, *rest):
        if self.boom and "issues/2/comments" in " ".join(argv):
            raise RuntimeError("runner died")
        return self.inner(argv, *rest)


def test_m2_grant_dropped_once_even_when_a_later_pr_raises(tmp_path):
    (tmp_path / "gh").mkdir()
    (tmp_path / "gh" / "demo.json").write_text(
        json.dumps({"prs": {"1": {"last_comment_id": 0}, "2": {"last_comment_id": 0}}}),
        encoding="utf-8")
    run = FlakyRun(FakeRunEnv().on("issues/1/comments", stdout=page(cmd(5))))
    drops: List[dict] = []
    gh = make(tmp_path, run, drops)
    with pytest.raises(RuntimeError):
        gh.step("demo", SLUG, two_prs(), NOW, lambda m: None)
    run.boom = False
    gh.step("demo", SLUG, two_prs(), NOW, lambda m: None)
    assert len(drops) == 1


def test_m3_first_non_404_failure_stops_the_rest_of_the_tick(tmp_path):
    run = FakeRunEnv().on("statuses/" + "a" * 40, code=1, stderr="HTTP 502")
    log: List[str] = []
    make(tmp_path, run, []).step("demo", SLUG, two_prs(), NOW, log.append)
    assert not any("issues/2" in c or "b" * 40 in c for c in joined(run))
    assert any("stopped" in line for line in log)


def test_m3_a_404_does_not_stop_the_tick(tmp_path):
    run = FakeRunEnv().on("issues/1/comments", code=1, stderr="HTTP 404")
    make(tmp_path, run, []).step("demo", SLUG, two_prs(), NOW, lambda m: None)
    assert any("issues/2/comments" in c for c in joined(run))


def test_m4_a_strangers_marker_comment_is_not_adopted(tmp_path):
    stranger = {"id": 9, "body": MARKER, "user": {"login": "mallory"}}
    run = (FakeRunEnv().on("api user", stdout='{"login": "ck-bot[bot]"}')
           .on("--paginate", stdout=page(stranger)))
    entry = make_entry(state="testing", batch_id="b1")
    gh = GithubSurface(GhApi(run, {}), tmp_path / "gh")
    gh.step("demo", SLUG, queue_of(entry, batch("testing")), NOW, lambda m: None)
    calls = joined(run)
    assert not any("PATCH" in c and "comments/9" in c for c in calls)
    assert any("-X POST repos/o/demo/issues/1/comments" in c for c in calls)
    assert state(tmp_path)["bot_login"] == "ck-bot[bot]"


def test_m4_the_bots_own_marker_comment_is_adopted(tmp_path):
    mine = {"id": 9, "body": MARKER, "user": {"login": "CK-Bot[bot]"}}
    run = (FakeRunEnv().on("api user", stdout='{"login": "ck-bot[bot]"}')
           .on("--paginate", stdout=page(mine)))
    entry = make_entry(state="testing", batch_id="b1")
    gh = GithubSurface(GhApi(run, {}), tmp_path / "gh")
    gh.step("demo", SLUG, queue_of(entry, batch("testing")), NOW, lambda m: None)
    assert any("-X PATCH repos/o/demo/issues/comments/9" in c for c in joined(run))
