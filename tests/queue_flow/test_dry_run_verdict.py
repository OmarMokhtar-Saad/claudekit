"""Dry-run verdicts: the one comment, cleanup and retries (V1, V2, V5, V6)."""
from __future__ import annotations

from claudekit.queue.gh_comment import MARKER
from tests.queue_flow.helpers.dry_fakes import PINNED, STAGED, DryRig

GOOD = "tests/test_x.py::test_one"
BAD = "bad id; rm -rf /"


def _finished(tmp_path, **result):
    r = DryRig(tmp_path)
    r.start()
    r.suite("done", **result)
    return r


def test_green_posts_one_comment_and_cleans_up(tmp_path, capsys):
    r = _finished(tmp_path, exit=0)
    base = r.run()["base_sha"]
    before = r.queue_files()
    r.step()
    r.step()
    [body] = r.api.bodies()
    assert r.api.calls[0][:4] == ["api", "-X", "POST", "repos/o/demo/issues/7/comments"]
    assert body.startswith("<!-- ck-queue-dry-run -->") and MARKER not in body
    assert "green" in body and PINNED in body and base and base in body
    assert r.run() is None and r.reaper.remote == {} and r.reaper.local == {}
    assert r.queue_files() == before and r.rig.queue().batches == []
    assert capsys.readouterr().out.count("dry-run demo#7: green") == 1


def test_red_names_failed_tests_and_drops_invalid_ids(tmp_path):
    many = [f"tests/test_x.py::test_{n}" for n in range(30)]
    r = _finished(tmp_path, exit=1, failed_tests=[BAD, GOOD, *many],
                  quarantined_failed=["tests/test_q.py::test_w", BAD],
                  flaky_tests=["tests/test_f.py::test_k", BAD])
    r.step()
    [body] = r.api.bodies()
    assert "red" in body and GOOD in body and BAD not in body
    assert "test_18" in body and "test_19" not in body
    assert "test_q.py::test_w" in body and "test_f.py::test_k" in body


def test_refusal_is_reported_without_shas(tmp_path):
    r = DryRig(tmp_path)
    r.rig.forge.by_pr.clear()
    r.request()
    for _ in range(4):
        r.step()
    [body] = r.api.bodies()
    assert "refused" in body and "no_facts" in body and r.run() is None


def test_gh_failure_retries_then_posts(tmp_path):
    r = _finished(tmp_path, exit=0)
    r.api.fail = True
    r.step()
    assert r.run()["state"] == "done" and r.run()["post_tries"] == 1
    assert not r.dry.holds_runner("demo") and STAGED in r.reaper.remote.values()
    r.api.fail = False
    r.step()
    assert len(r.api.calls) == 2 and "green" in r.api.bodies()[1] and r.run() is None


def test_gh_failure_is_dropped_after_three(tmp_path, capsys):
    r = _finished(tmp_path, exit=0)
    r.api.fail = True
    r.step()
    r.step()
    assert r.run() is not None
    report = r.step()
    assert r.run() is None and len(r.api.calls) == 3 and r.reaper.remote == {}
    assert "dry_run_comment_dropped:7" in report.notes
    assert "dry-run demo#7: green" in capsys.readouterr().out


def test_without_an_api_the_verdict_is_printed(tmp_path, capsys):
    r = _finished(tmp_path, exit=0)
    r.dry.d.api = None
    r.step()
    assert r.run() is None and r.api.calls == [] and r.reaper.remote == {}
    assert "dry-run demo#7: green" in capsys.readouterr().out
