### Retry receipt gate wired
- Changed: `retry-receipt-gate.py` now runs. It is registered in `dispatch-registry.json` under PreToolUse (Agent|Task, blocking), right after brief-contract-gate, so a subagent brief that asks to redo, retry or recreate work without a live-state receipt is refused.
