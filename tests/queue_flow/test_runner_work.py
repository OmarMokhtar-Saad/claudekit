"""Pro runner worker: result file, lease renewal and the lost-lease kill (fakes only)."""
from __future__ import annotations

import json
import signal

from claudekit.queue.runner_args import parse
from claudekit.queue.runner_work import Worker
from queue_flow.helpers.runner_fakes import (
    BATCH,
    BATCH2,
    NONCE,
    NONCE2,
    SHA,
    START_PID,
    FakeProcess,
    make_runner,
)


def prepared(tmp_path, kind="start", tests=(), codes=(0,)):
    tmp_path.mkdir(parents=True, exist_ok=True)
    rig = make_runner(tmp_path)
    job = rig.write_job(kind, tests)
    assert rig.lock.acquire(BATCH, NONCE, "start", START_PID, 120).status == "acquired"
    rig.spawn.queue = [FakeProcess(0, [None, None]), FakeProcess(0, list(codes))]
    return rig, job


def result(rig, name="result.json"):
    return json.loads((rig.run_dir() / name).read_text(encoding="utf-8"))


def test_green_run_writes_result_and_releases(tmp_path):
    rig, job = prepared(tmp_path)
    assert Worker(rig.work_deps()).run(job) == 0
    body = result(rig)
    assert body["exit"] == 0 and body["failed_tests"] == [] and body["lost"] is False
    assert rig.lock.read() is None


def test_red_run_lists_failures_and_drops_hostile_ids(tmp_path):
    rig, job = prepared(tmp_path, codes=(1,))
    rig.spawn.suite_log = "FAILED tests/a.py::t - x\nERROR tests/b.py\nFAILED ../../etc/passwd::t\n"
    Worker(rig.work_deps()).run(job)
    body = result(rig)
    assert body["exit"] == 1 and body["failed_tests"] == ["tests/a.py::t", "tests/b.py"]


def test_renew_called_at_interval(tmp_path):
    rig, job = prepared(tmp_path, codes=(None,) * 70 + (0,))
    calls = []
    real = rig.lock.renew
    rig.lock.renew = lambda *a: calls.append(rig.clock()) or real(*a)
    Worker(rig.work_deps()).run(job)
    gaps = [(b - a).total_seconds() for a, b in zip(calls, calls[1:])]
    assert len(calls) >= 2 and all(g >= rig.cfg.renew_s for g in gaps)


def lost_run(tmp_path, takeover):
    rig, job = prepared(tmp_path, codes=(None,) * 200)
    if takeover:
        rig.lock.renew = lambda *a: False
    else:
        rig.cfg.lock_path.unlink()
    Worker(rig.work_deps()).run(job)
    return rig


def test_renew_false_kills_group_and_writes_lost(tmp_path):
    rig = lost_run(tmp_path, takeover=True)
    suite_pid = 5001
    assert rig.kill.calls[0] == (suite_pid, signal.SIGTERM)
    body = result(rig)
    assert body["lost"] is True and body["exit"] == 126 and body["failed_tests"] == []


def test_renew_false_escalates_to_kill_after_grace(tmp_path):
    rig, job = prepared(tmp_path, codes=(None,) * 200)
    rig.kill.obey_term = False
    rig.lock.renew = lambda *a: False
    Worker(rig.work_deps()).run(job)
    assert [s for _, s in rig.kill.calls] == [signal.SIGTERM, signal.SIGKILL]


def test_lease_file_deleted_is_lost(tmp_path):
    rig = lost_run(tmp_path, takeover=False)
    assert result(rig)["exit"] == 126 and rig.kill.calls[0][1] == signal.SIGTERM


def test_lost_does_not_touch_new_holder(tmp_path):
    rig, job = prepared(tmp_path, codes=(None,) * 200)
    other = rig.make_lock()
    real = rig.lock.renew

    def takeover(*a):
        rig.cfg.lock_path.unlink()
        other.acquire(BATCH2, NONCE2, "start", 4001, 120)
        return real(*a)

    rig.lock.renew = takeover
    Worker(rig.work_deps()).run(job)
    (rig.run_dir() / "meta.json").write_text(json.dumps({"nonce": NONCE, "sha": SHA}), encoding="utf-8")
    held = rig.lock.read()
    assert held is not None and held.batch_id == BATCH2
    assert result(rig)["lost"] is True
    assert rig.runner.handle(parse(f"status {BATCH}")).body["suite"]["state"] == "lost"


def test_timeout_and_cancel_exit_codes(tmp_path):
    rig, job = prepared(tmp_path, codes=(None,) * 5000)
    Worker(rig.work_deps()).run(job)
    assert result(rig)["exit"] == 124 and result(rig)["timed_out"] is True
    rig, job = prepared(tmp_path / "c", codes=(None,) * 50)
    Worker(rig.work_deps(lambda: True)).run(job)
    assert result(rig)["exit"] == 143 and result(rig)["cancelled"] is True


def test_suite_spawn_failure_is_125_and_lock_released(tmp_path):
    rig, job = prepared(tmp_path)
    rig.spawn.missing = (rig.cfg.python,)
    Worker(rig.work_deps()).run(job)
    assert result(rig)["exit"] == 125 and rig.lock.read() is None


def test_caffeinate_spawned_and_skipped_when_missing(tmp_path):
    rig, job = prepared(tmp_path)
    Worker(rig.work_deps()).run(job)
    assert rig.spawn.calls[0]["argv"] == ["caffeinate", "-i", "-w", str(START_PID)]
    rig, job = prepared(tmp_path / "n")
    rig.spawn.missing = ("caffeinate",)
    rig.spawn.queue = rig.spawn.queue[1:]
    Worker(rig.work_deps()).run(job)
    assert result(rig)["exit"] == 0


def test_child_env_has_no_secrets(tmp_path):
    rig, job = prepared(tmp_path)
    Worker(rig.work_deps()).run(job)
    for call in rig.spawn.calls:
        assert not any(k.startswith("SSH_") or k == "GH_TOKEN" for k in call["env"])


def test_bad_job_is_refused(tmp_path):
    rig, job = prepared(tmp_path)
    bad = json.loads(job.read_text())
    bad["sha"] = "zz"
    job.write_text(json.dumps(bad), encoding="utf-8")
    try:
        Worker(rig.work_deps()).run(job)
    except Exception as exc:
        assert type(exc).__name__ == "JobError"
    else:
        raise AssertionError("bad sha accepted")
    outside = tmp_path / "job.json"
    outside.write_text(json.dumps({"batch_id": BATCH, "nonce": NONCE, "sha": SHA, "kind": "start"}))
    try:
        Worker(rig.work_deps()).run(outside)
    except Exception as exc:
        assert type(exc).__name__ == "JobError"
    else:
        raise AssertionError("outside job accepted")
