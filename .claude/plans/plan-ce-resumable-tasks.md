# Plan: Crash-safe resumable long tasks (CE ROADMAP #8065)

Status: planned (not started). Next step: Step 1.
Steps: 1 state schema + atomic store · 2 task-checkpoint.py script · 3 session-start discovery · 4 verify-before-done gate · 5 skill/doc wiring · 6 tests · 7 CHANGELOG + eval re-record
BLOCKING: the owner decisions at the end must be answered before build starts.

Tier: 3
Files: .claude/operations/scripts/task-checkpoint.py, .claude/hooks/session-start.sh, .claude/skills/autonomous-loop/SKILL.md, .claude/skills/context-keeper/SKILL.md, .claude/skills/context-keeper/references/save-resume.md, .claude/commands/resume-session.md, .claude/agents/verifier.md, tests/test_task_checkpoint.py, tests/test_session_start_resume.py, CHANGELOG.md, .claude/plans/plan-ce-resumable-tasks.md

Tier basis: a new ops script plus a SessionStart hook edit and two agent/skill prompts (hooks and agents are Tier 3 surfaces under CLAUDE.md).

## Source idea

ChaosEngine harness (ShaftHQ/chaosengine-harness, ROADMAP #8065 "crash-safe, resumable long tasks"; implemented in `harness/references/workflows/08-checkpoint-and-resume-after-interruption.md` and `durable-jobs.md`). Read as untrusted reference only. Its parts: (1) `checkpoint TASK STEP --start --workdir --prereq` writes a per-task file; (2) every step records the work root git HEAD; (3) `--verify` exits non-zero when the pushed HEAD has no checkpoint; (4) SessionStart lists unfinished tasks newest first with "Resume at:", marked stale after N days; (5) `resume TASK` re-checks prerequisites and names the likely cause (box restart, planned stop, host cap) in one line; (6) a planned-stop exit code means finish the step and start no new one; (7) refuse `/tmp` and `/dev/shm` as work roots; (8) unknown-outcome rule: never auto-retry a side effect whose completion is unknown.

## What claudekit already has (checked, not re-planned)

- `context-keeper` + `/save-session` + `/resume-session`: ONE freeform `.claude/session-context.md`, written by the model, auto-loaded by session-start, with freshness tiers (<4h full trust, >24h stale warning; `save-resume.md:83-98`). It is a single slot, prose, with no step ledger, no HEAD binding, no per-task file, no verify gate.
- `.claude/hooks/auto-checkpoint.sh`: git-stash snapshots at session end (work-state, not task-state; max 20).
- `autonomous-loop` SKILL.md: "each iteration creates a rollback checkpoint" (lines ~71-72) and iteration caps; nothing survives a crash of the loop itself and nothing is discovered on restart.
- `team.py --resume` resumes a landed team member only.
- `ck-bg` is NOT in this repo (it lives in the owner's user-level tooling); this plan neither depends on nor edits it. See open decision 4.
- `atomic_io.py` (ops script) already gives atomic writes; reuse it.

Gap: no per-task, step-granular, HEAD-bound, crash-surviving ledger and no "done needs a checkpoint at the pushed HEAD" gate. This is the idea to adopt. Nothing else in the CE spec is needed.

## Design

State: `.claude/state/tasks/<slug>.json` (git-ignored, like the worktree registry): `{schema, slug, created, work_root, prereqs[], steps:[{id, status: done|started|unknown, head, ts, note}], next, planned_stop, plan}`. Written only through `atomic_io.py`. One file per task so parallel tasks and worktrees do not collide; the slug is the plan slug when a plan exists.

`task-checkpoint.py` (stdlib, py3.9) subcommands:
- `start SLUG --workdir P [--prereq disk:5 --prereq cmd:name]`: refuses `/tmp`, `/private/tmp`, `/dev/shm` as the work root (exit 5), warns on `$TMPDIR`.
- `step SLUG STEP [--note T --next T --head SHA]`: records the step done with git HEAD of the work root (auto) and the exact next step. `--begin` records `started` BEFORE an irreversible or externally visible action; a `started` step with no `done` is an unknown outcome on resume.
- `resume SLUG`: re-checks prerequisites, prints one `Resume at: <next>` line plus one cause line (see decision 3), and lists unknown-outcome steps with "verify by hand, do not retry".
- `verify SLUG`: exit 7 when the work root's HEAD (or the pushed head) has no step recorded at it.
- `stop SLUG`: marks a planned stop (exit 3 semantics): finish or roll back the current step, start none.
- `list`: unfinished tasks newest first; older than `CK_RESUME_STALE_DAYS` (default 7) marked `[stale]`.

Wiring: session-start prints at most 3 unfinished-task lines (token budget: one line each, capped) beside the existing session-context load. `autonomous-loop` iterations call `step` at each phase boundary. `verifier` runs `verify` before approving a task that has a task file. `context-keeper` documents the split: session-context = conversation orientation, task file = durable step ledger; neither replaces the other.

## Steps

1. Schema and store: write `task-checkpoint.py` skeleton with the JSON schema and `atomic_io.py` writes; unit-test round trips and a mid-write kill (temp file left, original intact).
2. Subcommands `start/step/resume/verify/stop/list` with the exit codes above (3 planned stop, 5 bad root, 7 no checkpoint at HEAD).
3. `session-start.sh`: add a bounded `task-checkpoint.py list --max 3` call; fail-open (a missing script or bad JSON prints nothing and never blocks the session).
4. `verifier.md` and `autonomous-loop/SKILL.md`: add the `verify` call and per-phase `step` calls (prompt edits).
5. `context-keeper` SKILL.md, `save-resume.md`, `/resume-session`: document the split and have `/resume-session` also run `resume` for the newest unfinished task.
6. Tests (below), CHANGELOG entry.
7. Eval cassettes: edits to `.claude/agents/`, skills SKILL.md and `.claude/operations/scripts/` re-stale the eval cassettes (fingerprint in `scripts/evalcassette.py` `prompt_surface`). Implementation MUST re-record (for example `python3 scripts/run-evals.py --record --only <case>` per stale case) and commit the cassettes in the same PR, or the eval gate stays red.

## Tests (`tests/test_task_checkpoint.py`, `tests/test_session_start_resume.py`)

- Schema round trip; atomic write survives a killed writer (subprocess SIGKILL after temp write).
- `start` refuses `/tmp` and `/dev/shm` (exit 5); `$TMPDIR` warns.
- `step --begin` without a later `done` shows as unknown outcome in `resume`, and `resume` never prints a retry command for it.
- `verify` exits 7 on a fresh commit with no checkpoint, 0 after `step`; mutate the HEAD comparison and see the test fail.
- `list` ordering, `[stale]` marker at the day boundary (injected clock).
- session-start with a corrupt task file or missing script exits 0 and prints no task lines (fail-open); with 5 unfinished tasks prints exactly 3 lines.
- Two slugs written concurrently do not overwrite each other.
- Real-install check: run against a temp git repo, not the claudekit tree.

## Done when

`task-checkpoint.py` implements the six subcommands with the stated exit codes; SessionStart lists up to 3 unfinished tasks; `verifier` and `autonomous-loop` call it; the new tests pass and at least one (the HEAD-binding one) is shown failing under a mutation; `gen-plan-index.py --check` and `gen-docs.py --check` pass; stale eval cassettes are re-recorded; the plan is reviewed (reviewer score >= 90) and the approval recorded before any source edit.

## Out of scope

Replaying chat history; wrapping a model stream; a session event log; any `ck-bg` change; automatic retry of side effects.

## Open decisions for the owner

1. Store location: `.claude/state/tasks/` (git-ignored, per clone) or `~/.claude/tasks/` (survives repo re-clone, shared across worktrees)? Default proposed: repo-local.
2. Stale threshold: 7 days (CE default) or 3?
3. Cause line on resume (box restart vs host cap): CE reads boot time. Include a macOS `sysctl kern.boottime` check, or print only the prerequisites result?
4. Should `ck-bg` (user-level, not in this repo) call `task-checkpoint.py` itself, as a separate plan in its own repo?
5. Is `verify` a hard gate for verifier (score cap) or advisory output only?
