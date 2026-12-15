### Fixed
- `task-checkpoint.py list` and the session-start task display: one wrong-typed or incomplete task file is now skipped with a `WARN` on stderr instead of hiding every task.
- `task-checkpoint.py list --max` below 1 is rejected (it used to drop the oldest task or print nothing).
- `task-checkpoint.py step` refuses a finished task (exit 3); a repeated step id refreshes its entry in place instead of adding a duplicate; `disk:-5` and other out-of-range disk prereqs are rejected at `start`.
- Handoff receipt: the first pending path no longer loses its first letter (` M bar.py` was reported as `ar.py`).
- Quarantine register: an append after an unterminated last row no longer fuses the two rows.
- `flake_triage.py quarantine list --today notadate` reports an error (exit 2) instead of a traceback.
- Failed jest and vitest suites (`Test Suites:` / `Test Files` failed with all tests passing) count as a failure instead of an unmeasured gate.
- Tests: pin the task-store symlink-escape guard, the session-start injection scan on task lines, and the receipt version, 200-item caps and rename parsing.
