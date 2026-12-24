"""One serial rerun of the failed tests of a red batch suite, inside the same job and budget.

A pass turns the result green and names the ids as flaky; every doubt leaves the result as it
was. No import from ``runner_work`` (no cycle); dependencies arrive in ``RetryRun``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath
from typing import Any, Dict, List, Optional, Sequence, Tuple

from claudekit.queue.runner_checks import remaining_env, split_ids
from claudekit.queue.runner_docs import DocsOnly
from claudekit.queue.runner_passes import (
    _SUMMARY,
    PassEnv,
    build_passes,
    read_segment_tail,
    run_passes,
)
from claudekit.queue.runner_report import accounted, failed_tests

MAX_RETRY = 20
RETRY_LOG = "retry.log"
GIT_TIMEOUT_S = 60  # the batch diff is one local git call
RETRY_TAIL_BYTES = 65536  # the rerun summary sits in the last lines
_PASSED = re.compile(r"(\d+) passed")


@dataclass(frozen=True)
class RetryRun:
    deps: Any  # WorkDeps
    job: Any  # Job
    env_vars: Dict[str, str]
    slept_s: int


def candidates(out: Any, suite_log: Path) -> List[str]:
    """The failed ids worth one rerun; [] unless they account for the whole red suite."""
    if out.exit != 1 or not accounted(suite_log, out.offsets, out.codes):
        return []
    ids = failed_tests(suite_log, out.offsets[-len(out.codes):])  # not the checks pre-pass
    if not ids or len(ids) > MAX_RETRY or split_ids(ids)[1]:
        return []
    return ids


def _with_conftests(files: Sequence[str]) -> List[str]:
    """``files`` plus the ``conftest.py`` of each of their ancestor dirs, up to the root."""
    found = {str(d / "conftest.py") for f in files for d in PurePosixPath(f).parents}
    return sorted(found.union(files))


def changed_in_batch(run: RetryRun, files: Sequence[str]) -> Optional[bool]:
    """Whether the batch touched ``files`` or a conftest above them; None = unknown."""
    d, job = run.deps, run.job
    try:  # covers exec is None and git timeouts
        cfg = replace(d.cfg, fetch_timeout_s=min(d.cfg.fetch_timeout_s, d.cfg.lease_s // 2))
        base = DocsOnly(d.exec, cfg).base(job.worktree, job.sha)
        # trunk already holding the batch gives an empty diff, which proves nothing
        if base is None or base == job.sha:
            return None
        # the pathspec bounds the output, so the exec output cap cannot hide a changed file
        res = d.exec(["git", "-C", str(job.worktree), "diff", "--name-only", "-z", "--no-renames",
                      base, job.sha, "--", *[":(literal)" + f for f in _with_conftests(files)]], None, GIT_TIMEOUT_S)
        if res.returncode != 0:
            return None
        return bool(res.stdout)
    except Exception:
        return None


def _eligible(run: RetryRun, out: Any, suite_log: Path) -> List[str]:
    d, job = run.deps, run.job
    if job.kind != "start" or not d.cfg.retry_failed_once or run.slept_s:
        return []
    ids = candidates(out, suite_log)
    files = sorted({i.split("::")[0] for i in ids})
    if not ids or not all((job.worktree / f).is_file() for f in files):
        return []
    changed = changed_in_batch(run, files)
    if changed is not False:
        if changed is None:
            d.log.write("alert", "retry_skipped", job.batch_id, "batch diff unknown")
        return []
    return ids


def _passed_all(ids: Sequence[str], python: str, left: PassEnv) -> Tuple[Optional[str], bool]:
    """(stop, every id passed) for one serial pass."""
    res = run_passes(build_passes(python, ids, 0, True), left)
    if res.stop:
        return res.stop, False
    tail = read_segment_tail(left.log_path, res.offsets[0], None, RETRY_TAIL_BYTES)
    summaries = [line for line in tail.splitlines() if _SUMMARY.search(line)]
    counted = _PASSED.search(summaries[-1]) if summaries else None
    # a single pass skips finalize_exit, so exit 0 alone does not prove the tests ran
    ok = res.exit == 0 and counted is not None and int(counted.group(1)) == len(ids)
    return None, ok


def retry_once(run: RetryRun, out: Any, env: PassEnv, t0: float) -> Tuple[Optional[str], Any]:
    """(stop, outcome): ``out`` unchanged unless every failed id passes on the rerun.

    ``stop`` is "cancel" or "lost" when the job must end that way.
    """
    d, job = run.deps, run.job
    ids = _eligible(run, out, env.log_path)
    if not ids:
        return None, out
    if not env.renew():  # the git step ran outside the renew loop
        return "lost", out
    # own log: the suite's last segment is read to EOF when its failures are accounted
    path = d.cfg.run_dir(job.batch_id) / RETRY_LOG
    again = replace(env, log_path=path,
                    start=lambda a: d.spawn(a, job.worktree, run.env_vars, path))
    left = remaining_env(again, t0)
    if left is None:
        return None, out
    try:
        stop, ok = _passed_all(ids, d.cfg.python, left)
    except OSError:
        return None, out
    if stop in ("cancel", "lost"):
        return stop, out
    if stop or not ok:
        return None, out
    return None, replace(out, exit=0, flaky=tuple(ids))
