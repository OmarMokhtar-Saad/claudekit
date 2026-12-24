"""The worker's result file."""
from __future__ import annotations

import json
import os
from datetime import datetime
from typing import TYPE_CHECKING, Any, Callable, Dict, Sequence

from claudekit.queue.runner_config import RunnerConfig
from claudekit.queue.runner_report import accounted, failed_tests
from claudekit.queue.runner_suspend import fault_flags

if TYPE_CHECKING:
    from claudekit.queue.runner_work import Job, Outcome


def write_result(cfg: RunnerConfig, clock: Callable[[], datetime], names: Sequence[str],
                 job: Job, out: Outcome, started: datetime) -> None:
    result_name, log_name = names
    run_dir = cfg.run_dir(job.batch_id)
    untrusted = out.lost or out.infra_fault
    failed = [] if untrusted or out.flaky else failed_tests(run_dir / log_name, out.offsets)
    not_suite_s = out.slept_s + out.slot_wait_s
    body: Dict[str, Any] = {
        "version": 1, "batch_id": job.batch_id, "nonce": job.nonce, "sha": job.sha,
        "kind": job.kind, "exit": out.exit, "failed_tests": failed,
        "duration_s": int((clock() - started).total_seconds()) - not_suite_s,
        "timed_out": out.timed_out, "cancelled": out.cancelled, "lost": out.lost}
    body.update(fault_flags(out))
    stopped = out.timed_out or out.cancelled or untrusted or out.suspended
    body["failures_accounted"] = (out.exit == 1 and not stopped
                                  and accounted(run_dir / log_name, out.offsets, out.codes))
    if out.flaky:
        body["flaky_tests"] = list(out.flaky)
    if out.readers:
        body.update(docs_readers_run=True, changed_count=len(out.changed),
                    changed_files=list(out.changed[:50]), reader_files=list(out.readers))
    tmp = run_dir / (result_name + ".tmp")
    tmp.write_text(json.dumps(body, sort_keys=True), encoding="utf-8")
    os.replace(tmp, run_dir / result_name)
