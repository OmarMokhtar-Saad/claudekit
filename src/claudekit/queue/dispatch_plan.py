"""``Dispatcher.plan``: the dry run of the next tick's batch."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Dict, List

from claudekit.queue import batch as bt
from claudekit.queue import eligibility as el
from claudekit.queue import outage, staging
from claudekit.queue.bisect import Bisector
from claudekit.queue.dispatch_config import effective_cap
from claudekit.queue.schema_types import Entry

if TYPE_CHECKING:
    from claudekit.queue.dispatch import Dispatcher


def plan_batch(disp: Dispatcher, repo: str) -> Dict[str, Any]:
    """Dry run: the batch the next tick would build. Reads only; no store write, no push."""
    cfg = disp.d.cfg
    snap = disp.d.store.load(repo)
    repo_cfg = cfg.repos.get(repo)
    facts = disp.d.forge.facts(repo_cfg.slug if repo_cfg else repo, [e.pr for e in snap.entries])
    rules = disp._rules(snap)
    cap = effective_cap(cfg.batch_cap, snap.stats.median_suite_s or cfg.seed_suite_s)
    picked: List[Entry] = []
    excluded: List[Dict[str, Any]] = []
    for e in bt.select(snap, (), 10_000_000):
        f = facts.get(e.pr)
        heavy = disp._heavy(repo, snap.trunk, e) if f is not None else None
        reason = ("not_open" if f is None else "head_moved" if heavy is None
                  else el.evaluate(e, f, snap.trunk, rules, heavy))
        if reason is not None:
            excluded.append({"pr": e.pr, "reason": el.reason_code(reason)})
        elif len(picked) < cap:
            picked.append(e)
    out: Dict[str, Any] = {"repo": repo, "trunk": snap.trunk, "base_sha": None, "cap": cap,
                           "batch": None, "excluded": excluded, "conflicts": [],
                           "blocked": ("runner_outage" if outage.is_open(snap)
                                       else "bisecting" if Bisector.pending(snap) else None)}
    if disp.d.github is not None:
        out["github_calls"] = disp.d.github.plan(
            repo, repo_cfg.slug if repo_cfg else repo, snap, disp.d.clock())
    if not picked or out["blocked"]:
        return out
    git = disp.d.git_for(repo)
    base = git.fetch_trunk(snap.trunk)
    batch_id, _nonce = bt.make_ids(disp.d.clock(), disp.d.uuid)
    res = staging.build(git, snap.trunk, [(e.pr, e.head_sha) for e in picked], batch_id,
                        push=False)
    out["base_sha"] = base
    out["conflicts"] = [{"pr": p} for p in res.conflicts]
    out["excluded"] = excluded + [{"pr": p, "reason": "head_moved"} for p in res.moved]
    if res.merged:
        heads = {e.pr: e.head_sha for e in picked}
        out["batch"] = {"id": batch_id, "base_sha": base, "staging_sha": res.staging_sha,
                        "members": [{"pr": p, "head_sha": heads[p]} for p in res.merged]}
    return out
