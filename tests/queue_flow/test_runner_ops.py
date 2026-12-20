"""Pro runner ``failing`` and ``status`` verbs (fakes only)."""
from __future__ import annotations

import json

import pytest

from claudekit.queue.runner_args import parse
from claudekit.queue.runner_git import GitError
from queue_flow.helpers.runner_fakes import BATCH, BATCH2, NONCE, NONCE2, SHA, SHA2, make_runner

TESTS = "tests/a.py::t tests/b.py"


def failing(rig, batch=BATCH, sha=SHA, nonce=NONCE):
    return rig.runner.handle(parse(f"failing {batch} {sha} {nonce} {TESTS}"))


def status(rig, batch=BATCH):
    return rig.runner.handle(parse(f"status {batch}")).body


def test_failing_without_worktree_fetches_adds_and_spawns(tmp_path):
    rig = make_runner(tmp_path)
    reply = failing(rig)
    assert reply.code == 0 and reply.body["state"] == "started" and reply.body["tests"] == 2
    assert rig.exec.has("fetch") and rig.exec.has("worktree", "add")
    job = json.loads((rig.run_dir() / "job.json").read_text())
    assert job["tests"] == ["tests/a.py::t", "tests/b.py"] and job["kind"] == "failing"
    assert len(rig.spawn.calls) == 1


def test_failing_existing_worktree_at_head_is_scrubbed_not_added(tmp_path):
    rig = make_runner(tmp_path)
    tree = rig.cfg.worktree(BATCH)
    tree.mkdir(parents=True)
    reply = failing(rig)
    assert reply.code == 0
    assert not rig.exec.has("worktree", "add") and not rig.exec.has("fetch")
    names = [c for c in rig.exec.calls if "-C" in c and str(tree) in c]
    reset = next(i for i, c in enumerate(names) if "reset" in c)
    clean = next(i for i, c in enumerate(names) if "clean" in c)
    assert reset < clean and "--hard" in names[reset] and "-fdx" in names[clean]
    assert len(rig.spawn.calls) == 1


def test_failing_existing_worktree_other_head_is_rebuilt(tmp_path):
    rig = make_runner(tmp_path)
    rig.cfg.worktree(BATCH).mkdir(parents=True)
    rig.exec.head_sha = SHA2
    reply = failing(rig)
    assert reply.code == 0
    assert rig.exec.has("fetch") and rig.exec.has("worktree", "remove") and rig.exec.has("worktree", "add")


def test_failing_wrong_fetched_sha(tmp_path):
    rig = make_runner(tmp_path)
    rig.exec.fetch_sha = SHA2
    reply = failing(rig)
    assert reply.code == 2 and reply.body["error"] == "sha_mismatch"
    assert rig.spawn.calls == [] and rig.lock.read() is None


def test_failing_busy_with_other_batch(tmp_path):
    rig = make_runner(tmp_path)
    rig.runner.handle(parse(f"start {BATCH2} {SHA} {NONCE2}"))
    reply = failing(rig)
    assert reply.code == 3 and reply.body["error"] == "busy"


def test_failing_retry_alive_then_lost(tmp_path):
    rig = make_runner(tmp_path)
    failing(rig)
    again = failing(rig)
    assert again.body["state"] == "running" and again.body["already"] is True
    rig.pids.live.discard(rig.lock.read().pid)
    lost = failing(rig)
    assert lost.body["state"] == "lost" and len(rig.spawn.calls) == 1


def test_scrub_outside_worktree_parent_refused(tmp_path):
    rig = make_runner(tmp_path)
    with pytest.raises(GitError):
        rig.runner.d.git.scrub_worktree(tmp_path / "elsewhere")
    assert rig.exec.calls == []


def test_no_verb_yields_no_worktree_error(tmp_path):
    rig = make_runner(tmp_path)
    bodies = [failing(rig).body, failing(rig, sha=SHA2).body, status(rig)]
    rig.exec.fail["fetch"] = 1
    bodies.append(rig.runner.handle(parse(f"start {BATCH2} {SHA} {NONCE2}")).body)
    assert all(b.get("error") != "no_worktree" for b in bodies)


def test_status_never_started(tmp_path):
    rig = make_runner(tmp_path)
    body = status(rig)
    assert body["ok"] and body["lock"] is None and body["suite"] is None and body["failing"] is None


def test_status_running_then_done_with_nonce(tmp_path):
    rig = make_runner(tmp_path)
    rig.runner.handle(parse(f"start {BATCH} {SHA} {NONCE}"))
    assert status(rig)["suite"]["state"] == "running"
    result = {"exit": 0, "failed_tests": []}
    (rig.run_dir() / "result.json").write_text(json.dumps(result), encoding="utf-8")
    suite = status(rig)["suite"]
    assert suite["state"] == "done" and suite["nonce"] == NONCE and suite["result"] == result


def test_status_lost_when_worker_crashed(tmp_path):
    rig = make_runner(tmp_path)
    rig.runner.handle(parse(f"start {BATCH} {SHA} {NONCE}"))
    rig.pids.live.discard(rig.lock.read().pid)
    assert status(rig)["suite"]["state"] == "lost"


def test_status_lost_result_flag(tmp_path):
    rig = make_runner(tmp_path)
    rig.runner.handle(parse(f"start {BATCH} {SHA} {NONCE}"))
    (rig.run_dir() / "result.json").write_text('{"lost": true}', encoding="utf-8")
    assert status(rig)["suite"]["state"] == "lost"


def test_status_pid_recycled_is_lost(tmp_path):
    rig = make_runner(tmp_path)
    rig.runner.handle(parse(f"start {BATCH} {SHA} {NONCE}"))
    pid = rig.lock.read().pid
    rig.pids.start_times[pid] = "recycled"
    assert status(rig)["suite"]["state"] == "lost"
