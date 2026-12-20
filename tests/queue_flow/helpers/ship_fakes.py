"""Shared fakes for the ship tests: a recording fake `run`, a config builder, a ship rig."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple, Union

from claudekit.queue import receipt
from claudekit.queue.config import Config
from claudekit.queue.runner_git import ExecResult
from claudekit.queue.ship import ShipDeps
from claudekit.queue.ship_vcs import Vcs
from tests.queue_flow.helpers.fakes import NOW, SHA, FixedClock, seq_uuid

__all__ = ["FakeRun", "Call", "ok", "fail", "make_cfg", "NOW", "SHA", "FixedClock", "seq_uuid",
           "Rig", "ship_rig", "good_receipt", "pr_json", "BLOB"]

Answer = Union[ExecResult, Callable[[Sequence[str]], ExecResult]]
Call = Tuple[List[str], Optional[Path], float, Optional[bytes]]
BLOB = "c" * 40


def ok(stdout: str = "") -> ExecResult:
    return ExecResult(0, stdout, "")


def fail(stderr: str = "boom", code: int = 1) -> ExecResult:
    return ExecResult(code, "", stderr)


class FakeRun:
    """Scripted answers keyed by argv prefix; an unscripted call raises AssertionError."""

    def __init__(self, script: Optional[Dict[Tuple[str, ...], Answer]] = None) -> None:
        self.script: Dict[Tuple[str, ...], Answer] = dict(script or {})
        self.calls: List[Call] = []

    def on(self, *prefix: str, answer: Answer) -> "FakeRun":
        self.script[tuple(prefix)] = answer
        return self

    def __call__(self, argv: Sequence[str], cwd: Optional[Path], timeout: float,
                 stdin: Optional[bytes]) -> ExecResult:
        self.calls.append((list(argv), cwd, timeout, stdin))
        best: Optional[Tuple[str, ...]] = None
        for prefix in self.script:
            if tuple(argv[:len(prefix)]) == prefix and (best is None or len(prefix) > len(best)):
                best = prefix
        if best is None:
            raise AssertionError(f"unscripted call: {list(argv)}")
        answer = self.script[best]
        return answer(argv) if callable(answer) else answer

    def argvs(self) -> List[List[str]]:
        return [call[0] for call in self.calls]

    def count(self, *prefix: str) -> int:
        return sum(1 for argv in self.argvs() if argv[:len(prefix)] == list(prefix))


def make_cfg(tmp_path: Path, role: str = "air", air_host: Optional[str] = "air.example.invalid",
             trunk: Optional[Dict[str, str]] = None) -> Config:
    return Config(role=role, state_dir=tmp_path / "state", inbox_dir=tmp_path / "inbox",
                  mirror_dir=tmp_path / "mirror", air_host=air_host,
                  trunk=dict(trunk if trunk is not None else {"demo": "main"}))


def pr_json(number: int = 7, state: str = "OPEN", sha: str = SHA, title: str = "Add demo",
            base: str = "main") -> dict:
    return {"number": number, "state": state, "headRefOid": sha, "title": title,
            "author": {"login": "someone"}, "baseRefName": base}


@dataclass
class Rig:
    run: FakeRun
    vcs: Vcs
    cfg: Config
    deps: ShipDeps
    common: Path
    prs: List[dict] = field(default_factory=list)

    def sent(self) -> bool:
        """True when a push, a PR create or an ssh call happened."""
        return any(self.run.count(*p) for p in (("git", "push"), ("gh", "pr", "create"), ("ssh",)))


def good_receipt(rig: Rig, **kw) -> None:
    fields = dict(sha=SHA, scope="full", cmd="pytest -q", exit=0, duration_s=1.0, tests_ran=5,
                  rules_sha=BLOB, at="2026-12-20T12:00:00Z")
    fields.update(kw)
    rec = receipt.Receipt(**fields)  # type: ignore[arg-type]
    folder = receipt.receipts_dir(rig.common)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{rec.sha}.json").write_text(json.dumps(asdict(rec)), encoding="utf-8")


def ship_rig(tmp_path: Path, role: str = "air", branch: str = "feat/demo", dirty: str = "",
             origin: str = "git@example.invalid:acme/demo.git", prs: Optional[List[dict]] = None,
             env: Optional[Dict[str, str]] = None, with_receipt: bool = True,
             air_host: Optional[str] = "air.example.invalid", head: str = SHA) -> Rig:
    common = tmp_path / "common"
    run = FakeRun()
    deps = ShipDeps(run=run, clock=FixedClock(), rand=lambda: "abc123", uuid_factory=seq_uuid(),
                    env=dict(env or {}), sessions_root=tmp_path / "sessions")
    rig = Rig(run, Vcs(run, tmp_path), make_cfg(tmp_path, role=role, air_host=air_host), deps,
              common, list(prs or []))

    def create(_argv: Sequence[str]) -> ExecResult:
        rig.prs.append(pr_json(sha=head))
        return ok("https://example.invalid/acme/demo/pull/7\n")

    run.on("git", "rev-parse", "HEAD", answer=ok(head + "\n"))
    run.on("git", "rev-parse", "--abbrev-ref", answer=ok(branch + "\n"))
    run.on("git", "rev-parse", "--git-common-dir", answer=ok(str(common) + "\n"))
    run.on("git", "status", answer=ok(dirty))
    run.on("git", "config", answer=ok(origin + "\n") if origin else fail("", 1))
    run.on("git", "push", answer=ok())
    run.on("gh", "pr", "list", answer=lambda _a: ok(json.dumps(rig.prs)))
    run.on("gh", "pr", "create", answer=create)
    run.on("ssh", answer=ok())
    if with_receipt:
        good_receipt(rig)
    return rig
