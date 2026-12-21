# Plan: queue batch linger

Tier: 2 (dispatcher behaviour, opt-in, default off)

## Problem
`Dispatcher._build` builds a batch the moment one entry is ready, so PRs enqueued minutes apart
each get their own ~25 min batch. Add `dispatch.batch_linger_s` so the dispatcher waits to group.

## Design
- New pure function `batch.should_linger(queue, excluded, cap, linger_s, now) -> bool` in
  src/claudekit/queue/batch.py. It takes the same waiting set as `select` (ready, no batch_id).
  Returns True only when: linger_s > 0, waiting is non-empty, `len(waiting) < cap`, no waiting
  entry has the `hotfix` label, and the oldest `ready_at` (parsed with `parse_iso`) is less than
  `linger_s` seconds before `now`. An unparsable/missing `ready_at` counts as old (no linger).
- `Dispatcher._build(repo, cap, report)` calls it right after the existing guards (paused, active
  batch, bisect pending, oracle holds runner) and before `bt.select`, with `now = self.d.clock()`
  and `self.d.cfg.batch_linger_s`. The cap passed is the effective cap (slow suite -> 1 means a
  single waiting entry already reaches cap, so no linger). The clock is the injected `Deps.clock`;
  `ready_at` is the per-entry field set at promotion in `_apply_judged`. No new state.
- `DispatchConfig.batch_linger_s: int = 0`, key added to `_KEYS`, parsed with
  `_int(raw, "batch_linger_s", 0, 0, 86400) or 0` (rejects negative, bool, non-int, > 1 day).
- Linger 0 returns False before touching entries: behaviour identical to today.
- Docs: add `"batch_linger_s": 0` to the INSTALL.md config example and a short note under it.

## Files:
- src/claudekit/queue/batch.py (add `should_linger`; file stays well under 300 lines)
- src/claudekit/queue/dispatch.py (gate in `_build`)
- src/claudekit/queue/dispatch_config.py (field, key, parse)
- docs/queue-flow/INSTALL.md (key documented)
- tests/queue_flow/test_dispatch_linger.py (new, under 200 lines)
- tests/queue_flow/test_dispatch_config.py (validation cases)
- changelog.d/queue-batch-linger.md (user-visible config key)

## Steps
1. Tests first (red): in test_dispatch_linger.py with `Rig(..., batch_linger_s=N)`:
   linger 0 builds at once; young entry (ready_at = now - 60, linger 600) -> no batch;
   old entry (ready_at = now - 700) -> builds; cap reached (2 young entries, batch_cap=2) -> builds;
   hotfix young entry -> builds; two entries 3 min apart with linger 600 land in one batch after
   the older one ages out. Config: negative, True, "5", 1.5, 86401 rejected; default 0.
2. Implement batch.should_linger, config field, dispatch gate. 3. Docs. 4. ruff + targeted pytest.

## Tests
`/Users/omarmokhtar/.local/ck-queue/venv/bin/python -m pytest -q -p no:cacheprovider tests/queue_flow`
plus a mutation: make `should_linger` return False and show the young-entry test fails.

## Security
Config int bounded 0..86400; no new I/O, no secrets, no new inputs from the forge.

## Rollback
Set `batch_linger_s` to 0 (or remove the key) in the dispatch config, or revert the commit.
The change only runs where the dispatcher runs (the Air); needs a dispatcher deploy there.

## Agreed rules checked
G-040: no module-level mutable state (clock injected via Deps, pure function), source files under
300 lines, test file under 200, one helper for the decision. G-036: n/a. G-046: no push in this
task. G-034/G-041: not games / not Allure.
