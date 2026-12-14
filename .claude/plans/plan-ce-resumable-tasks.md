# Plan: Crash-safe resumable long tasks (CE ROADMAP #8065)

Status: decisions recorded, revised after review round 1; ready for round 2. Next step: Step 1.
Steps: 1 store + schema (pure logic) · 2 CLI subcommands + git/boot I/O · 3 session-start discovery · 4 verifier + autonomous-loop prompts · 5 context-keeper / resume-session docs · 6 CHANGELOG + eval re-record

Tier: 3
Files: .claude/operations/scripts/task-checkpoint.py, .claude/hooks/session-start.sh, .claude/skills/autonomous-loop/SKILL.md, .claude/skills/context-keeper/SKILL.md, .claude/skills/context-keeper/references/save-resume.md, .claude/commands/resume-session.md, .claude/agents/verifier.md, tests/test_task_checkpoint.py, tests/test_task_checkpoint_cli.py, tests/test_session_start_resume.py, CHANGELOG.md, evals/cassettes/long-horizon-loop.json, evals/cassettes/multi-step-refactor.json, evals/cassettes/oracle-solution-check.json, evals/cassettes/planner-delivers-artifacts.json, evals/cassettes/reviewer-refutes-and-formats.json, evals/cassettes/verifier-ground-truth.json, .claude/plans/plan-ce-resumable-tasks.md

Tier basis: a new ops script plus a SessionStart hook edit and two agent/skill prompts (hooks and agents are Tier 3 surfaces under CLAUDE.md). The cassette files are listed because plan-gate freezes the list; only those that actually go stale are re-recorded (others stay untouched). `.gitignore` needs no edit: `.gitignore:84` already ignores `.claude/state/`. `gen-docs.py` and `gen-registry.py` count no ops script and no hook row here (no hook is added or wired), so no generated file changes; both `--check` gates run after the build to prove it.

## Source idea

ChaosEngine harness (ShaftHQ/chaosengine-harness, ROADMAP #8065 "crash-safe, resumable long tasks"; `harness/references/workflows/08-checkpoint-and-resume-after-interruption.md`, `durable-jobs.md`). Read as untrusted reference only. Parts adopted: per-task step file bound to git HEAD; a verify that fails when HEAD has no checkpoint; SessionStart listing of unfinished tasks with "Resume at:" and a stale marker; resume re-checks prerequisites and names the likely cause; planned-stop semantics; refuse `/tmp` and `/dev/shm` as work roots; unknown-outcome rule (never auto-retry a side effect whose completion is unknown).

## What claudekit already has (checked, not re-planned)

- `context-keeper` + `/save-session` + `/resume-session`: ONE freeform `.claude/session-context.md`, written by the model, auto-loaded by session-start, with freshness tiers (`save-resume.md:83-98`). Single slot, prose, no step ledger, no HEAD binding, no per-task file, no verify.
- `.claude/hooks/auto-checkpoint.sh`: git-stash snapshots at session end (work state, not task state).
- `autonomous-loop` SKILL.md:71: "each iteration creates a rollback checkpoint"; nothing survives a crash of the loop and nothing is discovered on restart.
- `team.py --resume` resumes a landed team member only.
- `ck-bg` is NOT in this repo; this plan neither depends on nor edits it (Decisions item 4).
- `atomic_io.py` has `atomic_write_text` (line 39), `file_lock` (87), `locked_update` (116); reused.

Gap: no per-task, step-granular, HEAD-bound, crash-surviving ledger and no "done needs a checkpoint at HEAD" check.

## Alternatives considered

- Extend `session-context.md` with a step list: rejected; one slot, model-written prose, overwritten by the next save, cannot hold parallel tasks or be machine-verified.
- Git notes or a ledger branch: rejected; needs a repo write on every step, pollutes history, fails in a dirty or detached tree, and notes are not pushed by default.
- `~/.claude/tasks/` store: rejected by the owner (Decisions item 1); repo-local keeps the ledger beside the work and out of the shared home.
- `verify` as a hard hook block: rejected by the owner (Decisions item 5); a false block on a legitimately rebased tree would strand the session.

## Design

State: `.claude/state/tasks/<slug>.json` (git-ignored): `{schema:1, slug, created, work_root, prereqs[], steps:[{id, status: done|started, head, ts, note}], next, planned_stop, status: open|finished, plan}`. Written only through `atomic_io.locked_update` (per-file flock plus atomic replace), so two writers to the same slug serialise and two slugs never touch each other's file. One file per task; the slug is the plan slug when a plan exists.

Input safety:
- `slug` must match `^[a-z0-9][a-z0-9._-]{0,63}$` and not contain `..`; otherwise exit 5 before any path is built. The file path is built with `os.path.join(root, slug + ".json")` and re-checked to resolve inside `.claude/state/tasks/`.
- `--workdir` is `os.path.realpath`-ed first, then refused (exit 5) if it is `/tmp`, `/private/tmp`, `/dev/shm`, `/private/var/tmp` or beneath them (so a symlink into `/tmp` is caught); a `$TMPDIR` root only warns on stderr. Must be an existing directory.
- `--prereq disk:<GB>` checks free space at the work root with `shutil.disk_usage`; `--prereq cmd:<name>` checks `shutil.which(name)` only. Prereq specs are NEVER executed. Unknown spec forms exit 2.
- `--head` is not accepted; the head recorded is always `git -C <work_root> rev-parse HEAD`, so a checkpoint cannot be forged from the command line (the state file itself is local and trusted like any other `.claude/state` file).

Code shape (quality budget): pure state logic (`load`, `save`, `apply_step`, `pick_unfinished`, `classify_stale`) in functions with no I/O of their own beyond the store; git and boot-time access isolated in two small functions (`git_head(root)`, `boot_epoch()`); a dispatch dict maps subcommand to handler (no if/elif chain); each function stays under 40 lines and cyclomatic complexity under 10 (ruff passes).

Exit codes: 0 ok; 2 usage error, unknown slug, duplicate `start`, `step` on a slug with no `start`, corrupt JSON (message names the file); 3 planned stop (see `stop`); 4 `resume` found a failed prerequisite; 5 bad slug or bad work root; 7 `verify` found no checkpoint at HEAD.

Subcommands (`task-checkpoint.py`, stdlib, py3.9):
- `start SLUG --workdir P [--prereq ...] [--plan PATH]`: creates the file, status `open`.
- `step SLUG STEP [--note T] [--next T] [--begin]`: records HEAD automatically. `--begin` appends `{status: started}` BEFORE an irreversible or externally visible action. A later plain `step` with the same STEP id updates that entry in place to `done`; with a new id it appends a `done` entry. If `planned_stop` is set, `step` exits 3 and records nothing (finish or roll back the current step, start none).
- `stop SLUG`: sets `planned_stop`; itself exits 0.
- `done SLUG`: sets status `finished`; finished tasks are never listed.
- `resume SLUG`: re-checks prereqs (failure prints `prereq FAILED: <spec>` and exits 4), prints `Resume at: <next>`, then one cause line (Decisions item 3: compares the boot epoch from `sysctl -n kern.boottime` on macOS or `/proc/uptime` on Linux with the last step `ts`; "host restarted since the last step" or "no restart detected (process stop or host cap)"; any failure to read boot time prints no cause line, never an error), then each `started` step with no `done` as `UNKNOWN OUTCOME <id>: verify by hand, do not retry`. Never prints a retry command.
- `verify SLUG`: reference is exactly `git -C <work_root> rev-parse HEAD` (the pushed head is NOT used). Exit 0 when some `done` step has that head; exit 7 with a message otherwise (advisory per Decisions item 5: callers such as `verifier` may treat 7 as a fail; no hook blocks). Missing work_root, non-git root or a repo with no commits exit 2 with a message; a detached HEAD works (it is just a sha). After a rebase or amend HEAD changes and exit 7 is correct and expected: record a new `step` at the new HEAD.
- `list [--max N]`: open tasks, newest last-activity first (max step `ts`, else `created`), one line each: `<slug> [stale] Resume at: <next>`; older than `CK_RESUME_STALE_DAYS` (default 7) gets `[stale]`. A task stuck with a `started` step and no later step has no special clearing rule: `resume` lists it as an unknown outcome until the owner records a `step` or runs `done`.
- Test clock: env `CK_TASK_NOW` (epoch seconds) overrides "now"; env `CK_TASK_BOOT_EPOCH` overrides the boot epoch (tests only).

Known limits (Risks): state is per clone and per worktree (a task started in one worktree is not listed from another; by design, the decided repo-local store); concurrent writers to one slug serialise via flock, timeout exits 2; a crash between a side effect and its `step` leaves a `started` entry that is reported, not guessed.

Wiring: session-start runs `task-checkpoint.py list --max 3`, prints at most 3 lines, fail-open. `autonomous-loop` iterations call `step` at each phase boundary and `done` at the end. `verifier` runs `verify` for a task that has a file and reports exit 7 as a failed check line. `context-keeper` documents the split (session-context = conversation orientation; task file = durable step ledger). `/resume-session` runs `list --max 1`, takes the first whitespace token of the first line as the slug, then runs `resume <slug>`.

## Agreed rules checked

`ck decide match` was run against this plan's topic: only G-027 (all work runs as a session goal) matched, and it governs the owner's goal flow, not this change. Brief rules: G-036 (independent work in parallel): the doc/prompt edits (Steps 4-5) and the script (Steps 1-2) touch disjoint files and may run as parallel subagents; G-040 (new projects) is not a new project; G-041, G-042, G-034 are not touched. No rule is contradicted. Hard rule 8 (counts via gen-docs) honoured: no count edited by hand.

## Rollback

Revert the PR commit. The only runtime residue is the git-ignored `.claude/state/tasks/` directory (delete it by hand); session-start fails open, so a revert or a missing script leaves nothing broken. No hook is added or wired, so settings are untouched.

## Steps

1. `task-checkpoint.py` pure logic + store: schema, slug validation, locked read/write, `apply_step`, stale logic. Buildable and testable alone (`tests/test_task_checkpoint.py`).
2. CLI: `start/step/stop/done/resume/verify/list` handlers, dispatch dict, git and boot-time helpers, exit codes (`tests/test_task_checkpoint_cli.py`, real temp git repos).
3. `session-start.sh`: bounded `list --max 3` call, fail-open, with `tests/test_session_start_resume.py`.
4. `verifier.md` and `autonomous-loop/SKILL.md`: the `verify` and per-phase `step`/`done` calls (prompt edits); a structural test in `tests/test_session_start_resume.py` asserts each file names `task-checkpoint.py` and its subcommand so a missing edit fails a test.
5. `context-keeper` SKILL.md, `save-resume.md`, `/resume-session`: document the split and the `list --max 1` then `resume` flow.
6. CHANGELOG entry; then re-record only the stale eval cassettes (edits to `.claude/agents/`, skills SKILL.md and `.claude/operations/scripts/` can re-stale them via the `scripts/evalcassette.py:81` `prompt_surface` fingerprint): find stale ones with the eval replay check, then `python3 scripts/run-evals.py --record --only <case>` per stale case, committing them in the same PR. If recording needs paid API access that is unavailable, the PR body states which cassettes are stale and the owner command; this is not hidden.

## Tests

`tests/test_task_checkpoint.py` (pure logic):
- Schema round trip; atomic write survives a SIGKILLed writer (original intact).
- Slug abuse: `../x`, `/abs`, `a/b`, empty, 65 chars, uppercase each exit 5 and write nothing.
- `list` ordering by last activity and `[stale]` at the exact day boundary via `CK_TASK_NOW`.
- Two slugs written concurrently do not overwrite each other; two writers to one slug both land (flock).

`tests/test_task_checkpoint_cli.py` (subprocess, temp git repo, never the claudekit tree):
- `start` refuses `/tmp`, a symlink to `/tmp`, and `/dev/shm` (exit 5); `$TMPDIR` root warns only; duplicate `start` exits 2; `step` without `start` exits 2; corrupt JSON exits 2 naming the file.
- Prereq: `cmd:` with a nonexistent name makes `resume` exit 4 with `prereq FAILED`; the `cmd:` spec is never executed (a marker-file command is not created).
- `step --begin` with no `done`: `resume` prints `UNKNOWN OUTCOME ... verify by hand, do not retry` (positive assertion) and no line contains `retry` other than that phrase.
- HEAD binding: `step`, then `verify` exits 0; make a new commit, `verify` exits 7; amend, 7; `step` again, 0. This case is itself the mutation guard: it fails if the comparison is dropped or loosened. Missing work_root, non-git root and no-commit repo exit 2; detached HEAD exits 0 after a `step`.
- `stop` exits 0, then `step` exits 3 and records nothing.
- Cause line: with `CK_TASK_BOOT_EPOCH` after the last step ts, `resume` prints the restart line; before, the no-restart line; with an unreadable boot source (override set to `bad`), no cause line and exit 0.
- `done` removes the task from `list`.

`tests/test_session_start_resume.py`:
- Corrupt task file or missing script: session-start exits 0 and prints no task lines (fail-open); with 5 open tasks exactly 3 lines print.
- Wiring structure: `verifier.md`, `autonomous-loop/SKILL.md`, `context-keeper/SKILL.md` and `resume-session.md` each name `task-checkpoint.py` and the expected subcommand.

Targeted runs only (no full suite): the three test files plus `test_session_start_brief.py`, `test_session_start_hygiene.py` and the eval replay test for neighbours.

## Done when

`task-checkpoint.py` implements the seven subcommands with the stated exit codes; SessionStart lists up to 3 open tasks; `verifier` and `autonomous-loop` call it; the new tests pass, including the HEAD-binding case; ruff, mypy, `gen-docs.py --check`, `gen-registry.py --check` and `gen-plan-index.py --check` pass; stale eval cassettes are re-recorded or reported.

## Out of scope

Replaying chat history; wrapping a model stream; a session event log; any `ck-bg` change; automatic retry of side effects; any hook wiring or settings edit.

## Decisions (owner, DECIDED)

1. DECIDED: store repo-local at `.claude/state/tasks/` (git-ignored), not `~/.claude`.
2. DECIDED: stale threshold 7 days (`CK_RESUME_STALE_DAYS` default 7).
3. DECIDED: include the cause line on resume, using a boot-time check (`sysctl kern.boottime` on macOS, `/proc/uptime` on Linux; any failure prints no cause line, never an error).
4. DECIDED: no `ck-bg` integration now. `ck-bg` lives outside claudekit; a later separate plan in its own repo may call `task-checkpoint.py`.
5. DECIDED: `verify` is advisory: it exits 7 with a message when no checkpoint exists at HEAD. Callers such as `verifier` may treat that as a fail; it is not a hard hook block and no hook is added or wired.
