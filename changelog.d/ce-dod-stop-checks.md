### Added
- `dod-stop-gate.py` now also checks independent review (a push or PR after the last code edit with no `code-reviewer`/`reviewer` subagent after it), delivery (code edited after the last commit/push/PR) and, opt-in, the learning loop (no `reflection-receipt` in the session ledger). Modes `CK_DOD_REVIEW`, `CK_DOD_DELIVERY` (default `warn`) and `CK_DOD_LEARNING` (default `off`) take `off|warn|block`. All failing checks are reported in one message, so the single Stop interruption shows everything.

### Fixed
- The `dod-stop-gate.py` context advisory and the new warnings are now emitted as a `systemMessage` on stdout; on exit 0 the stderr text was never shown.
