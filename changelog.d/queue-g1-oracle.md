### Queue
- G1 oracle: while the runner is idle the dispatcher re-runs the suite on every dry-landed batch (one confirm re-run for failures, flakes tolerated) and cross-checks member CI; needs a PAT with Checks: Read.
- `ck queue oracle` shows the G1 counter (PASS / COUNTING / FAIL with `blocked_by`), plus `preflight` and owner-typed `restart --yes` / `retry`.
