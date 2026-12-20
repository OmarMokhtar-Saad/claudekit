# Carry-over for queue-flow step plans (blueprint v2 APPROVED 91, round 2, 2026-12-20)

The blueprint's review record is bound to its bytes: do not edit it. Fold these into the step plans.

- All steps: spell out gen-docs output paths (README.md, AGENTS.md, docs/AGENTS.md, docs/ARCHITECTURE.md,
  docs/SKILLS.md, docs/HOOKS.md, src/claudekit/cli/main.py) instead of "gen-docs outputs" (reviewer MINOR).
- S1: absolute imports only; never run scripts from inside src/claudekit/queue/ or cli/queue/ (stdlib `queue`
  shadowing, reviewer MINOR). config.py has no host defaults (no <dispatcher-host>, no IPs): claudekit is public.
- S3/S8: hooks are registered in `.claude/hooks/dispatch-registry.json` (e.g. :67 block-no-verify), not directly in
  settings.json. Rework `scripts/queue-register-hooks.py` around the dispatch registry; check whether that file is
  owner-only. Existing hooks that import claudekit: .claude/hooks/output_filter.py, session-memory-context.py —
  copy their import pattern.
- S7: block-no-verify is registered with matcher "Bash" only (dispatch-registry.json:67), so a Write/Edit block
  there never fires live. Use a Write|Edit-matched hook (new entry or an existing write guard) for receipts/inbox.
- S8: on the Pro there is no local inbox: the grant hook must send grants via `ssh <air_host> ck queue enqueue
  --kind grant` (transport from S7). Define `/queue adopt <pr>` (writes the adopt file for this cwd from the PR's
  work_id).
- S11: ETA with no running batch: E term = 0 and the first batch has no wait, i.e.
  `eta_s = ceil(position / B) × (S + U)` when idle.
- S4: `docs/claudekit/mocks/` does not exist in this repo; pick the location with the owner (G-042 convention).
- v2 drops the design's review receipt (design :40) and the conflict/fix workers: claudekit PRs auto-land on tests
  alone. Owner call; raise when S13 is planned.
- Before the plan/docs PR: claudekit is public. The plan and design copy name hosts, users, accounts and private-network details.
  Ask the owner or sanitize before committing them.

## Owner answers 2026-12-20 (after blueprint v2 approval)
- Public repo privacy: **sanitize** host names, macOS users (queue user, merge user) and private-network details in the
  blueprint, carry-over and design before the plan/docs PR (placeholders such as `<dispatcher-host>`; real values
  only in local config).
- S4 mock location: **docs/mocks/** (new top-level folder in claudekit).
- Landing: **batch suite only** (green batch suite + required statuses); no per-PR review receipt and no
  conflict/fix workers in v2; revisit at S13.
