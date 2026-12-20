"""Fixtures for the board tests: a three-state queue, a hostile queue set, seed and CLI runner."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import List, Tuple

from claudekit.queue import checks
from claudekit.queue.schema_types import Batch, Queue, Stats
from claudekit.queue.store import Store
from queue_flow.helpers.fakes import NOW, SHA, make_entry

SRC = str(Path(__file__).resolve().parents[3] / "src")
XSS = "<script>alert(1)</script>"
BREAKOUT = 'x" onmouseover="alert(1)'


def _batch(batch_id: str, state: str = "testing") -> Batch:
    return Batch(id=batch_id, base_sha=SHA, staging_sha=SHA, members=[], state=state,
                 nonce="n", started_at="2026-12-20T11:50:00Z", worktree="/w")


def _stats(**kw) -> Stats:
    base = dict(median_suite_s=540, red_rate_last20=0.1, over_20min_total=4,
                last_tick_at="2026-12-20T11:58:00Z", pro_reachable_at="2026-12-20T11:57:00Z",
                mirror_at="2026-12-20T11:55:00Z")
    base.update(kw)
    return Stats(**base)


def three_state_queue() -> Queue:
    queue = Queue(repo="demo", stats=_stats(), batches=[_batch("batch-2026-12-20-0007")])
    ready = make_entry(pr=101, title="ready one", state="ready", position=1, eta_s=540,
                       work_id="wk-a", batch_id="batch-2026-12-20-0007")
    failed = make_entry(pr=102, title="failed one", state="failed", position=2, attempts=2,
                        work_id="wk-b", failure_reason="lock not released",
                        failed_tests=["test_lock"], over_20min=True)
    owner = make_entry(pr=103, title="owner one", position=3, work_id="wk-a",
                       labels=["needs-owner"])
    for entry in (ready, failed, owner):
        queue.entries.append(entry)
        checks.append_event(queue, entry, entry.state, "seed note", NOW)
    return queue


def hostile_queues() -> List[Tuple[str, Queue]]:
    queue = Queue(repo="demo", stats=_stats(last_tick_at=XSS, mirror_at=XSS),
                  batches=[_batch(XSS)])
    entry = make_entry(pr=7, title=XSS, author=XSS, work_id=XSS, machine=XSS, state="failed",
                       labels=[XSS], failure_reason=XSS, failed_tests=[XSS], batch_id=XSS)
    queue.entries.append(entry)
    checks.append_event(queue, entry, "failed", XSS, NOW)
    other = Queue(repo=BREAKOUT, entries=[make_entry(pr=8, title=BREAKOUT)])
    return [("demo", queue), (BREAKOUT, other)]


def seed(root: Path, *queues: Queue) -> None:
    for queue in queues:
        Store(root, lambda: NOW)._write_unlocked(queue)


def run_ck(tmp_path: Path, *argv: str) -> subprocess.CompletedProcess:
    env = dict(os.environ, HOME=str(tmp_path / "home"), PYTHONPATH=SRC)
    return subprocess.run([sys.executable, "-m", "claudekit.cli.main", "queue", *argv],
                          capture_output=True, text=True, env=env, timeout=60)
