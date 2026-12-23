"""A ``DryRun`` over the dispatcher ``Rig``: fake gh API and reaper git, seeded requests."""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from claudekit.queue.dispatch import TickReport
from claudekit.queue.dispatch_ports import ForgeError
from claudekit.queue.dry_run import DryRun, DryRunDeps
from claudekit.queue.dry_run_store import DryRunStore, make_handler
from claudekit.queue.handlers import build_handlers
from tests.queue_flow.helpers.dispatch_fakes import FakeStagingGit, Rig, facts
from tests.queue_flow.helpers.reaper_fakes import FakeReaperGit

PINNED = "a" * 40  # FakeStagingGit.fetch_pr and facts() default to it
STAGED = "d" * 40  # FakeStagingGit.tree_head


class FakeGhApi:
    def __init__(self) -> None:
        self.calls: List[List[str]] = []
        self.fail = False

    def call(self, args: Sequence[str], read: bool = False) -> str:
        self.calls.append(list(args))
        if self.fail:
            raise ForgeError("gh_failed")
        return ""

    def bodies(self) -> List[str]:
        return [a[-1][len("body="):] for a in self.calls]


class PushingGit(FakeStagingGit):
    """A push makes the branch visible to the fake reaper, so deletes can be asserted."""

    def __init__(self, reaper: FakeReaperGit) -> None:
        super().__init__()
        self.reaper = reaper

    def push_batch(self, tree: Path, batch_id: str) -> None:
        super().push_batch(tree, batch_id)
        self.reaper.add_batch(batch_id, STAGED)


class DryRig:
    def __init__(self, tmp_path: Path, entries: Sequence[Any] = (), prs: Sequence[int] = (7,),
                 oracle: Optional[Any] = None) -> None:
        self.rig = Rig(tmp_path, entries)
        for pr in prs:
            self.rig.forge.by_pr.setdefault(pr, facts())
        self.reaper, self.api = FakeReaperGit(), FakeGhApi()
        self.git = PushingGit(self.reaper)
        d = self.rig.disp.d
        d.git_for = lambda repo: self.git
        self.runs = DryRunStore(self.rig.cfg.state_dir / "dry-run")
        d.handlers = build_handlers(dry_run=make_handler(self.runs, self.rig.cfg.repos))
        self.dry = DryRun(DryRunDeps(
            d.cfg, d.store, self.runs, d.forge, d.git_for, d.pro, d.clock, d.uuid,
            d.allow_paths, lambda repo: self.reaper, self.api, oracle))

    def request(self, pr: int = 7, at: str = "2026-12-20T11:00:00.000001Z") -> None:
        self.runs.put_request({"repo": "demo", "pr": pr, "head_sha": PINNED, "requested_at": at,
                               "tries": 0, "losses": 0})

    def step(self, **kw: Any) -> TickReport:
        report = TickReport("demo")
        self.dry.step("demo", self.rig.cfg.repos["demo"], report, **kw)
        return report

    def run(self) -> Any:
        return self.runs.load_run("demo")

    def pending(self) -> List[Any]:
        return self.runs.requests("demo")

    def starts(self) -> List[Any]:
        return [args for verb, args in self.rig.pro.calls if verb == "start"]

    def start(self) -> None:
        self.request()
        self.step()

    def suite(self, state: str, **result: Any) -> None:
        """The Pro's status replies name this run's nonce and staged sha."""
        run = self.run()
        body = {"nonce": run["nonce"], "sha": run["staging_sha"], "state": state,
                "result": result or None}
        self.rig.pro.replies["status"] = {"ok": True, "kind": "ok", "suite": body, "lock": None}

    def later(self, seconds: int) -> TickReport:
        self.rig.clock.moment += timedelta(seconds=seconds)
        return self.step()

    def verbs(self, verb: str) -> int:
        return sum(1 for v, _ in self.rig.pro.calls if v == verb)

    def queue_files(self) -> Dict[str, bytes]:
        return {p.name: p.read_bytes() for p in self.rig.cfg.state_dir.glob("*.json")}
