### Retry receipt gate
- Added: `retry-receipt-gate.py` (PreToolUse Agent/Task, blocking, fail closed) refuses a subagent brief that says redo/retry/restart/recreate/reopen without a live-state receipt (a `Live state:` line, `gh pr`/`git ls-remote`/`git status` named, or "already exists"). Ported from ChaosEngine's VERIFY-DROPPED. It ships unwired: the owner adds the dispatch-registry row.
