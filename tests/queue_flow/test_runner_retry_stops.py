"""Stops around the rerun: cancel, lost lease, shared budget, suspend (S1-S5)."""
from __future__ import annotations

from queue_flow.helpers.quarantine_logs import FAIL_ID
from queue_flow.helpers.retry_rig import HookExec, retries, retry_rig, run_retry


def test_s1_cancel_during_the_retry(tmp_path):
    rig, job = retry_rig(tmp_path, retry=(None, 0))
    body = run_retry(rig, job, cancelled=lambda: bool(retries(rig)))
    assert (body["exit"], body["cancelled"]) == (143, True)
    assert "flaky_tests" not in body and len(retries(rig)) == 1


def test_s2_lease_lost_during_the_retry(tmp_path):
    rig, job = retry_rig(tmp_path, retry=[None] * 12 + [0])
    released = []
    rig.lock.release = lambda *a: released.append(a)

    def cancelled():
        if retries(rig) and rig.cfg.lock_path.exists():
            rig.cfg.lock_path.unlink()
        return False

    body = run_retry(rig, job, cancelled=cancelled)
    assert (body["exit"], body["lost"]) == (126, True)
    assert not released and len(retries(rig)) == 1


def test_s3_retry_only_gets_the_remaining_budget(tmp_path):
    rig, job = retry_rig(tmp_path, p1=[None] * 45 + [1], retry=[None] * 30 + [0])
    body = run_retry(rig, job)
    assert (body["exit"], body["timed_out"], body["failed_tests"]) == (1, False, [FAIL_ID])
    assert rig.kill.calls and len(retries(rig)) == 1


def test_s4_git_step_spending_the_budget_skips_the_retry(tmp_path):
    rig, job = retry_rig(tmp_path)
    rig.exec = HookExec(on_diff=lambda: rig.clock.advance(100))
    assert run_retry(rig, job)["exit"] == 1
    assert len(retries(rig)) == 0


def test_s5_run_across_a_suspend_is_not_retried(tmp_path):
    rig, job = retry_rig(tmp_path, p1=(None, 1))
    gaps = [100]

    def sleep(seconds):
        rig.clock.advance(seconds + (gaps.pop() if gaps else 0))

    body = run_retry(rig, job, sleep=sleep)
    assert (body["exit"], body["suspended"]) == (125, True)
    assert len(retries(rig)) == 0
