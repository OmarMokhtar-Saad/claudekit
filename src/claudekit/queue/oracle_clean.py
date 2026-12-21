"""Oracle cleanup stage: delete the run branches it pushed and drop the sha pin."""
from __future__ import annotations

from claudekit.queue.oracle_deps import OracleDeps
from claudekit.queue.oracle_store import Journal
from claudekit.queue.oracle_types import OracleEntry

_FINAL = ("match", "mismatch", "unresolved")


def _clean_entry(deps: OracleDeps, repo: str, entry: OracleEntry) -> None:
    reaper = deps.reaper_for(repo)
    for run_id in entry.run_ids:
        branch = f"queue/batch-{run_id}"
        if reaper.remote_tip(branch) == entry.staging_sha:  # a moved tip is never ours to delete
            reaper.delete_remote(branch)
    deps.git_for(repo).unpin(entry.parent_id)
    entry.cleaned = True


def clean(deps: OracleDeps, repo: str, journal: Journal) -> None:
    """Idempotent; a failure leaves ``cleaned`` False so the next tick retries."""
    changed = False
    for entry in journal.entries:
        if entry.state not in _FINAL or entry.cleaned:
            continue
        try:
            _clean_entry(deps, repo, entry)
            changed = True
        except Exception:
            continue
    if changed:
        deps.journal.save(journal)
