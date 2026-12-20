"""Pro runner ``start`` verb: launch flow, retries and failure paths (fakes only)."""
from __future__ import annotations

import json
import os
import signal

from claudekit.queue.runner_args import parse
from queue_flow.helpers.runner_fakes import (
    BATCH,
    BATCH2,
    NONCE,
    NONCE2,
    SHA,
    SHA2,
    START_PID,
    make_runner,
)


def start(rig, batch=BATCH, sha=SHA, nonce=NONCE):
    return rig.runner.handle(parse(f"start {batch} {sha} {nonce}"))


def index_of(rig, *words):
    return next(i for i, c in enumerate(rig.exec.calls) if all(w in c for w in words))


def test_happy_path_order_spawn_and_lease(tmp_path):
    rig = make_runner(tmp_path)
    reply = start(rig)
    assert reply.code == 0
    assert reply.body["state"] == "started" and reply.body["batch_id"] == BATCH
    assert reply.body["nonce"] == NONCE and reply.body["sha"] == SHA
    fetch = index_of(rig, "fetch")
    rev = index_of(rig, "FETCH_HEAD^{commit}")
    add = index_of(rig, "worktree", "add")
    assert fetch < rev < add
    assert len(rig.spawn.calls) == 1
    argv = rig.spawn.calls[0]["argv"]
    assert "runner-work" in argv and argv[argv.index("--job") + 1] == str(rig.run_dir() / "job.json")
    pid = next(iter(rig.spawn.procs))
    lease = rig.lock.read()
    assert lease.pid == pid and lease.pgid == pid and lease.proc_start == f"started-{pid}"
    assert (rig.run_dir() / "meta.json").exists()
    assert json.loads((rig.run_dir() / "job.json").read_text())["sha"] == SHA


def test_fetch_argv_has_double_dash_before_remote(tmp_path):
    rig = make_runner(tmp_path)
    start(rig)
    argv = rig.exec.calls[index_of(rig, "fetch")]
    assert argv[argv.index("--") + 1] == rig.cfg.remote


def test_sha_mismatch_releases_lock_without_spawn(tmp_path):
    rig = make_runner(tmp_path)
    rig.exec.fetch_sha = SHA2
    reply = start(rig)
    assert reply.code == 2 and reply.body["error"] == "sha_mismatch"
    assert not rig.exec.has("worktree", "add") and rig.spawn.calls == []
    assert rig.lock.read() is None


def test_other_batch_while_locked_is_busy(tmp_path):
    rig = make_runner(tmp_path)
    start(rig)
    reply = start(rig, batch=BATCH2, nonce=NONCE2)
    assert reply.code == 3 and reply.body["error"] == "busy"
    assert reply.body["holder"]["batch_id"] == BATCH


def test_same_retry_while_alive_is_already(tmp_path):
    rig = make_runner(tmp_path)
    start(rig)
    reply = start(rig)
    assert reply.code == 0 and reply.body["already"] is True and reply.body["state"] == "running"
    assert len(rig.spawn.calls) == 1


def test_retry_after_pre_handover_death_respawns_once(tmp_path):
    rig = make_runner(tmp_path)
    assert rig.lock.acquire(BATCH, NONCE, "start", START_PID, 120).status == "acquired"
    rig.pids.live.discard(START_PID)
    rig.pids.live.add(START_PID + 1)
    rig.runner.d.pid = START_PID + 1
    reply = start(rig)
    assert reply.code == 0 and reply.body["state"] == "started"
    assert len(rig.spawn.calls) == 1


def test_retry_after_worker_death_is_lost_without_respawn(tmp_path):
    rig = make_runner(tmp_path)
    start(rig)
    before = rig.lock.read()
    rig.pids.live.discard(before.pid)
    reply = start(rig)
    assert reply.code == 0 and reply.body["state"] == "lost" and reply.body["already"] is True
    assert len(rig.spawn.calls) == 1
    assert rig.lock.read() == before


def test_retry_after_worker_death_with_result_is_already_run(tmp_path):
    rig = make_runner(tmp_path)
    start(rig)
    rig.pids.live.discard(rig.lock.read().pid)
    (rig.run_dir() / "result.json").write_text("{}", encoding="utf-8")
    reply = start(rig)
    assert reply.code == 2 and reply.body["error"] == "already_run"
    assert rig.lock.read() is None and len(rig.spawn.calls) == 1


def test_existing_result_is_already_run(tmp_path):
    rig = make_runner(tmp_path)
    rig.run_dir().mkdir(parents=True)
    (rig.run_dir() / "result.json").write_text("{}", encoding="utf-8")
    reply = start(rig)
    assert reply.code == 2 and reply.body["error"] == "already_run"
    assert rig.lock.read() is None and rig.spawn.calls == []


def test_handover_false_kills_group_and_fails(tmp_path):
    rig = make_runner(tmp_path)
    rig.lock.handover = lambda *a: False
    reply = start(rig)
    assert reply.code == 4
    assert rig.kill.calls == [(5000, signal.SIGTERM)]


def test_fetch_failure_releases_lock(tmp_path):
    rig = make_runner(tmp_path)
    rig.exec.fail["fetch"] = 1
    reply = start(rig)
    assert reply.code == 4 and reply.body["error"] == "fetch_failed"
    assert rig.lock.read() is None and rig.spawn.calls == []


def test_spawn_failure_releases_lock(tmp_path):
    rig = make_runner(tmp_path)
    rig.spawn.missing = (rig.runner.d.executable,)
    reply = start(rig)
    assert reply.code == 4 and reply.body["error"] == "spawn_failed"
    assert rig.lock.read() is None


def test_reap_removes_old_foreign_worktree_only(tmp_path):
    rig = make_runner(tmp_path)
    old, keep = rig.cfg.worktree(BATCH2), rig.cfg.worktree(BATCH)
    other = tmp_path / "wt" / "unrelated"
    for p in (old, keep, other):
        p.mkdir(parents=True)
    past = rig.clock().timestamp() - rig.cfg.reap_after_s - 10
    for p in (old, keep):
        os.utime(p, (past, past))
    start(rig)
    assert any("remove" in c and str(old) in c for c in rig.exec.calls)
    assert not any("remove" in c and str(other) in c for c in rig.exec.calls)
