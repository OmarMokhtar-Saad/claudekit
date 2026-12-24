"""The lander: pushes one oracle-cleared would_land batch to main per tick, behind a full recheck."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional

from claudekit.queue import batch as batch_mod
from claudekit.queue import land_rules
from claudekit.queue.app_token import TokenError
from claudekit.queue.checks import iso_utc
from claudekit.queue.dispatch_ports import ForgeError
from claudekit.queue.oracle_store import OracleStoreError
from claudekit.queue.schema_types import Batch, Queue
from claudekit.queue.staging_git import StagingGitError

TRUNK = "main"


@dataclass(frozen=True)
class LandDeps:
    store: Any
    journal: Any  # OracleStore
    forge: Any
    git_for: Callable[[str], Any]
    tokens: Any  # has token_for(slug)
    clock: Callable[[], datetime]
    audit_root: Path


class Lander:
    def __init__(self, deps: LandDeps) -> None:
        self.d = deps

    def _pick(self, repo: str, queue: Queue) -> Optional[Batch]:
        journal = self.d.journal.load(repo)
        if journal is None:
            return None
        cleared = {e.parent_id for e in journal.entries if land_rules.oracle_clears(e)}
        return next((b for b in queue.batches
                     if b.state == "would_land" and b.id in cleared), None)

    def _journal_sha(self, repo: str, batch: Batch) -> str:
        journal = self.d.journal.load(repo)
        entry = next((e for e in (journal.entries if journal else [])
                      if e.parent_id == batch.id), None)
        return entry.staging_sha if entry else ""

    def _facts(self, repo: str, slug: str, queue: Queue, batch: Batch, git: Any,
               trunk: str) -> Any:
        members = batch_mod.members_of(queue, batch)
        prs = self.d.forge.facts(slug, [m.pr for m in members])
        branch = git.fetch_branch(batch.id)
        has = branch is not None and git.has_commit(branch)
        ff = has and git.is_ancestor(trunk, batch.staging_sha)
        return land_rules.LandFacts(queue.paused, prs, trunk, branch, bool(has), bool(ff),
                                    self._journal_sha(repo, batch))

    def _stale(self, repo: str, batch_id: str, reason: str) -> None:
        with self.d.store.transaction(repo) as queue:
            batch = batch_mod.find_batch(queue, batch_id)
            if batch is not None and batch.state == "would_land":
                batch_mod.apply_stale(queue, batch, self.d.clock(), f"land stale: {reason}")

    def _finish(self, repo: str, batch_id: str, sha: str, report: Any) -> None:
        now = self.d.clock()
        with self.d.store.transaction(repo) as queue:
            batch = batch_mod.find_batch(queue, batch_id)
            if batch is None:
                return
            prs = [m["pr"] for m in batch.members]
            batch_mod.apply_landed(queue, batch, sha, now)
        line = {"at": iso_utc(now), "repo": repo, "batch": batch_id, "sha": sha, "prs": prs}
        try:
            self.d.audit_root.mkdir(parents=True, exist_ok=True)
            with open(self.d.audit_root / "land.log", "a", encoding="utf-8") as fh:
                fh.write(json.dumps(line, sort_keys=True) + "\n")
        except OSError:
            report.notes.append("land_log_failed")

    def _push(self, repo: str, slug: str, batch: Batch, git: Any, report: Any) -> bool:
        try:
            token = self.d.tokens.token_for(slug)
        except TokenError as exc:
            report.notes.append(f"land_token:{exc.reason}")
            return False
        queue = self.d.store.load(repo)  # after the token: narrows the drop-before-push race
        again = batch_mod.find_batch(queue, batch.id)
        if (queue.paused or again is None or again.state != "would_land"
                or batch_mod.has_gone_member(queue, again)):
            return False
        res = git.push_main(batch.staging_sha, token)
        if res.returncode != 0:
            report.notes.append("land_push_failed")
            return False
        return True

    def _land(self, repo: str, slug: str, queue: Queue, batch: Batch, report: Any) -> None:
        git = self.d.git_for(repo)
        trunk = git.fetch_trunk(TRUNK)
        if land_rules.already_landed(batch, trunk, git.is_ancestor):
            self._finish(repo, batch.id, batch.staging_sha, report)
            report.notes.append(f"land_recovered:{batch.id}")
            return
        if batch_mod.has_gone_member(queue, batch):
            self._stale(repo, batch.id, "member_gone")
            report.notes.append("land_stale:member_gone")
            return
        facts = self._facts(repo, slug, queue, batch, git, trunk)
        reason = land_rules.recheck(batch, batch_mod.members_of(queue, batch), facts)
        if reason == "paused":
            return
        if reason is not None:
            self._stale(repo, batch.id, reason)
            report.notes.append(f"land_stale:{reason}")
            return
        if self._push(repo, slug, batch, git, report):
            self._finish(repo, batch.id, batch.staging_sha, report)
            report.notes.append(f"landed:{batch.id}")

    def step(self, repo: str, repo_cfg: Any, report: Any) -> None:
        slug = repo_cfg.slug
        if not land_rules.allowed(repo, slug):
            return
        queue = self.d.store.load(repo)
        if queue.paused:
            report.notes.append("land_paused")
            return
        try:
            batch = self._pick(repo, queue)
            if batch is not None:
                self._land(repo, slug, queue, batch, report)
        except OracleStoreError:
            report.notes.append("land_journal")
        except (ForgeError, StagingGitError) as exc:
            report.notes.append(f"land_error:{type(exc).__name__}")
