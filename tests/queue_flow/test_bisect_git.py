"""Bisector over real git: PR3 adds src/bad.py; the fake runner checks the pushed probe tip."""
from __future__ import annotations

import subprocess

from claudekit.queue.bisect import Bisector
from claudekit.queue.bisect_state import StateStore
from claudekit.queue.dispatch_reconcile import Waits
from claudekit.queue.schema_types import Batch
from tests.queue_flow.helpers.bisect_rig import FakeFailingPro
from tests.queue_flow.helpers.fakes import FixedClock, make_entry, seed_queue
from tests.queue_flow.helpers.gitfix import GitFix

BID = "b-20261220-abc123"


def test_real_git_bisect_finds_pr3(tmp_path):
    fix = GitFix(tmp_path)
    files = {1: {"src/p1.py": "p = 1\n"}, 2: {"src/p2.py": "p = 2\n"},
             3: {"src/bad.py": "x = 1\n"}, 4: {"src/p4.py": "p = 4\n"}}
    shas = [fix.make_pr(n, files[n]) for n in (1, 2, 3, 4)]
    base = fix.trunk_sha()
    entries = [make_entry(pr=i + 1, head_sha=s, state="ready", batch_id=BID,
                          failure_reason="red_batch", failed_tests=["t::x"])
               for i, s in enumerate(shas)]
    store = seed_queue(tmp_path / "state", "demo", entries)
    with store.transaction("demo") as queue:
        queue.batches.append(Batch(
            id=BID, base_sha=base, staging_sha="b" * 40, state="bisecting", nonce="c" * 32,
            members=[{"pr": e.pr, "head_sha": e.head_sha} for e in entries],
            started_at="2026-12-20T11:00:00Z", worktree=""))
    checked = []

    def exit_for(batch_id: str, sha: str) -> int:
        if batch_id == BID:
            return 1
        tip = fix.git("rev-parse", f"refs/heads/queue/batch-{batch_id}", cwd=fix.origin).strip()
        assert tip == sha
        checked.append(sha)
        probe = subprocess.run(["git", "cat-file", "-e", f"{sha}:src/bad.py"], cwd=fix.origin,
                               env=fix.env)
        return 0 if probe.returncode else 1

    bisector = Bisector(store, FakeFailingPro(exit_for), fix.staging(),  # type: ignore[arg-type]
                        StateStore(tmp_path / "bisect"), FixedClock(), Waits.of(600))
    for _ in range(40):
        result = bisector.step("demo")
        if result.kind != "wait":
            break
    assert result.kind == "culprit" and len(checked) == 3
    after = {e.pr: e for e in store.load("demo").entries}
    assert after[3].state == "failed" and after[1].state == "ready"
    refs = fix.origin_refs().splitlines()
    assert sum(1 for r in refs if r.startswith("refs/heads/queue/batch-")) == 3
    assert fix.trunk_sha() == base
    assert "-wt-batch-" not in fix.git("worktree", "list", cwd=fix.clone)
