# Plan: CE 4-signal stall detection (Q9)

Status: SKIP recommended
Tier: n/a (no code change proposed)
Files: none (no paths written by a build; this plan file only)

## Agreed rules checked

`ck decide match` was not run (no Bash tool in this session). Rules injected in the brief: G-040 (new projects start clean), G-041, G-042, G-044, G-034. None applies to a claudekit hook/script change, and no change is planned, so none is touched. UNVERIFIED: claudekit's own decisions store was not queried.

## Phase 0 (design precheck)

The audit row (audit-chaosengine-2026-12-14.md:75) says CE #859-#868 added "4-signal progress stall detection replacing fixed timeouts" to task_ledger / checkpoints, and suggests it could improve loop-operator. Checked against sources:

1. In the CE snapshot, `harness/runtime/task_ledger.py` has no stall logic. Its only staleness rule is age-based: `DEFAULT_STALE_DAYS = 7` (line 119), `stale_days()` (1027), and the `[stale]` tag (1053, 1093). The `--dismiss/--archive` flags for stale checkpoints (#864, line 1590) are hygiene, not stall detection.
2. The only stall detection in CE is in a different module, `harness/runtime/jobs.py`, the durable-job supervisor. `supervise()` (line 625) is a detached supervisor that does `subprocess.Popen` of an arbitrary command in its own process group, heartbeats a lease, and marks the job `stalled` after `--idle-timeout` seconds with no activity (lines 678-693). The activity signature (`_activity_signature`, line 573) is size plus mtime of `output.log`, `checkpoint.jsonl`, and each `--watch-log`. That is a file-activity idle timeout, not four named signals. `capture_process_tree` reads `/proc`.
3. In the snapshot, the explicit stall-related logic elsewhere is `continuation_gate.py` `MAX_STALL_ITERATIONS = 2` (line 53, enforced at 153). That is an iteration count and already has the same shape as loop-operator's "same output 2+ iterations" row.
4. UNVERIFIED: `ce-src/.git` is a directory but no git/Bash tool was available, so `git log` for #859-#868 could not be read. The literal "4-signal" wording appears in no file of the snapshot (grep of `*.py`, `*.md`, `*.sh`, `*.json`). The snapshot may predate those commits, or the audit paraphrased the PR titles. Either way, the mechanism found is the jobs.py one above.

Data model implied by a port: a long-lived supervisor that owns a child process, a lease file, heartbeats, and process-tree kill. The files that would carry the value (a new supervisor script, a lease store, a CLI entrypoint, a hook to read lease state) do not exist in claudekit.

## Why claudekit gains too little

- **No fixed timeouts to replace.** `.claude/agents/loop-operator.md` is prompt-only. Its triggers (lines 35-40) are iteration-based: identical output x2, error count growing for 3 iterations, no files changed for N>=3, max_iterations, and `non_product` failure class. None of them is a wall-clock timeout. A grep of `.claude/operations/scripts/task-checkpoint.py` finds one timeout-related line, `except TimeoutError` at line 88, and that is the file-lock wait, not task progress.
- **The loop-operator already is a multi-signal stall detector** (output repetition, error trend, file-change absence, iteration cap, failure class). CE's file-mtime idle signal would be a fifth heuristic that the agent cannot observe without a supervisor writing `output.log` and `checkpoint.jsonl`. Claudekit's loops run inside the Claude Code session; there is no external process whose logs claudekit controls.
- **Boundary conflict.** Porting jobs.py means a detached Popen supervisor, process groups, `/proc` reads and signal handling. CLAUDE.md hard rule 8 requires bash 3.2/macOS safety, and the audit's own section D and row 9 record "no resident process" and "no model client" as design limits. This is also an ~850-line module (jobs.py is past line 700), over the 300-line source cap, and would have to be split into several files.
- **Agent-prompt cost.** Wiring a new signal into loop-operator needs more than a few lines (new inputs, new report field `stall_reason`, new pause reason). Per the brief, that is an owner decision, not part of this plan.

## Owner decision (only if the owner still wants it)

Smallest viable alternative, not recommended now: add one row to the loop-operator trigger table, "No new commit, no changed file and no new checkpoint in the last N iterations -> Pause + warn" (merge of the existing "No files changed" row with `task-checkpoint.py` checkpoint recency, as read from the task's checkpoint file). This is a 2-3 line prompt edit plus a behavioural check. Its value is small because "No files changed in last N iterations" already exists at line 37.

## Recommendation

SKIP Q9. Update the audit row 75 to "Checked 2026-12-14: stall detection lives in CE jobs.py (durable-job supervisor, file-activity idle timeout), not task_ledger; claudekit has no supervisor and no fixed timeouts. SKIPPED." No Files, tests, validation, or changelog.d fragment are needed because nothing is built.

## Risk and open points

- UNVERIFIED: CE git history for #859-#868 was not readable, so a 4-signal implementation newer than the snapshot may exist. If the owner wants certainty, re-run this check with `git -C <ce-src> log --oneline -S"stall" -- harness/runtime` from a session with Bash.
- Rollback: none (nothing changed).

## Checked paths

- /Users/omarmokhtar/IdeaProjects/claudekit/.claude/plans/audit-chaosengine-2026-12-14.md (row at line 75)
- /Users/omarmokhtar/IdeaProjects/claudekit-ce-stall-detect/.claude/operations/scripts/task-checkpoint.py
- /Users/omarmokhtar/IdeaProjects/claudekit-ce-stall-detect/.claude/agents/loop-operator.md
- /private/tmp/claude-501/s/409146486444/scratchpad/ce-src/harness/runtime/jobs.py
- /private/tmp/claude-501/s/409146486444/scratchpad/ce-src/harness/runtime/task_ledger.py
- /private/tmp/claude-501/s/409146486444/scratchpad/ce-src/harness/hooks/continuation_gate.py
