"""CI verdict table (pure) and the gh adapter over a fake RunEnv."""
from __future__ import annotations

import json

import pytest

from claudekit.queue.dispatch_ports import ForgeError
from claudekit.queue.forge_ci import CiFacts, GhCi, summarize
from tests.queue_flow.helpers.dispatch_fakes import FakeRunEnv

SHA = "a" * 40


def run(name, conclusion="success", status="completed", **kw):
    return {"name": name, "status": status, "conclusion": conclusion, **kw}


def status(context, state="success", **kw):
    return {"context": context, "state": state, **kw}


def test_all_success_is_ok():
    assert summarize([run("a"), run("b")], [status("s")]) == CiFacts("ok")


def test_failure_names_the_check():
    facts = summarize([run("a"), run("b", "failure")], [])
    assert facts.verdict == "failed" and facts.failed == ("b",)


@pytest.mark.parametrize("conclusion", ["timed_out", "action_required", "startup_failure"])
def test_other_failure_conclusions(conclusion):
    assert summarize([run("a"), run("b", conclusion)], []).verdict == "failed"


def test_in_progress_is_pending_and_failure_beats_pending():
    assert summarize([run("a"), run("b", None, "in_progress")], []).verdict == "pending"
    assert summarize([run("a", "failure"), run("b", None, "queued")], []).verdict == "failed"


def test_cancelled_is_unknown_even_beside_successes():
    assert summarize([run("a"), run("b", "cancelled")], [status("s")]).verdict == "unknown"


def test_only_skipped_neutral_stale_is_unknown():
    for conclusion in ("skipped", "neutral", "stale"):
        assert summarize([run("a", conclusion)], []).verdict == "unknown"


def test_skipped_beside_success_is_ok_and_listed():
    facts = summarize([run("a"), run("b", "skipped"), run("c", "neutral")], [])
    assert facts == CiFacts("ok", (), ("b", "c"))


def test_nothing_at_all_is_unknown():
    assert summarize([], []).verdict == "unknown"


def test_status_error_and_pending():
    assert summarize([run("a")], [status("s", "error")]).verdict == "failed"
    assert summarize([run("a")], [status("s", "pending")]).verdict == "pending"


def test_rerun_pair_latest_wins():
    pair = [run("a", "failure", id=1), run("a", "success", id=2)]
    assert summarize(pair, []).verdict == "ok"
    running = [run("a", "failure", id=1), run("a", None, "in_progress", id=2)]
    assert summarize(running, []).verdict == "pending"


def _page(*runs):
    return json.dumps({"total_count": len(runs), "check_runs": list(runs)})


def test_ghci_two_pages_and_argv():
    env = FakeRunEnv()
    env.on("check-runs", _page(run("a")) + _page(run("b", "failure")))
    env.on("/status", json.dumps({"state": "success", "statuses": [status("s")]}))
    facts = GhCi(env, {}).member_ci("o/r", SHA)
    assert facts.verdict == "failed" and facts.failed == ("b",)
    first = env.argvs()[0]
    assert first[:3] == ["gh", "api", "--paginate"] and "filter=latest" in first[3]
    assert len(env.calls) == 2


def test_ghci_403_is_ci_forbidden():
    env = FakeRunEnv().on("check-runs", "", 1, "HTTP 403: Resource not accessible by integration")
    with pytest.raises(ForgeError) as err:
        GhCi(env, {}).member_ci("o/r", SHA)
    assert err.value.reason == "ci_forbidden"


def test_ghci_other_failure_and_bad_json():
    with pytest.raises(ForgeError) as err:
        GhCi(FakeRunEnv().on("check-runs", "", 1, "boom"), {}).member_ci("o/r", SHA)
    assert err.value.reason == "gh_failed"
    with pytest.raises(ForgeError) as err:
        GhCi(FakeRunEnv().on("check-runs", "{nope"), {}).member_ci("o/r", SHA)
    assert err.value.reason == "bad_json"


def test_ghci_bad_args_refused_before_any_process():
    env = FakeRunEnv()
    for slug, sha in (("o/r", "zz"), ("bad slug", SHA), ("o/r;x", SHA)):
        with pytest.raises(ForgeError):
            GhCi(env, {}).member_ci(slug, sha)
    assert env.calls == []
