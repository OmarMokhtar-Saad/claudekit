### Changed
- `plan-implementer` takes one step or a small group (at most 3 steps, 5 files) per spawn and reads plan ranges only.
- Reviewer rounds 2+ judge prior findings only (new non-blocking issues go to `FOLLOW_UPS:`), and `/review` checks the round count before preparing a delta.
- Docs now say a declared agent model is a ceiling, not a guarantee; the planner row in `docs/AGENTS.md` shows Opus.
