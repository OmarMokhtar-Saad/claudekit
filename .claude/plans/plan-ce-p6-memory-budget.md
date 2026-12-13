# Implementation Plan: ce-p6a-memory-budget (runtime nudge before the MEMORY.md index is cut)

Tier: 2
Files: `.claude/hooks/memory-budget.py`, `.claude/hooks/dispatch-registry.json`, `tests/fixtures/owner_settings_pending.json`, `tests/test_memory_budget_hook.py`, `tests/test_silent_failure_lint.py`, `docs/LEARNING_LOOP.md`, `README.md`, `AGENTS.md`, `docs/HOOKS.md`, `CHANGELOG.md`, `.ai/SESSION_STATE.md`, `.ai/CHANGELOG_AI.md`

## Status / next step
- **Status:** revised 2026-12-13 after review (86 REVISE); branch `ce/p6-memory-budget`. Replaces the 18-file P6 draft; the ratchet half is now P6b (see Deferred).
- **Next step:** Step 1 (plan lines 40-52)
- **Step map:** Step 1 -> 40-52; Step 2 -> 53-58; Step 3 -> 59-64; Step 4 -> 65-69; Step 5 -> 70-73; Step 6 -> 74-78; Step 7 -> 79-84
- **Tier re-stated:** Tier 2 (12 files, advisory hook that cannot block, no security/schema surface; the prior Tier 3 rested on 18 files plus a CI ratchet, both gone). The `Files:` list is kept and complete, so plan-gate binds identically if it still classes `.claude/hooks/` as Tier 3 by path.
- **Open owner decisions:** (1) apply the two `settings.json` entries from `tests/fixtures/owner_settings_pending.json` (owner-only, Step 7 handoff); (2) confirm the Stop `systemMessage` renders (probe in a fresh session); (3) P6b ratchet stays deferred unless the evidence in "Deferred" appears; say if you want it anyway; (4) `CLAUDE.md` is deliberately NOT edited (root floor, see Risk).

## Agreed rules checked
Source: `ck decide match`, run by the main session 2026-12-13, output in `/Users/omarmokhtar/IdeaProjects/claudekit/.claude/plans/phase0-chaosengine-2026-12-13.txt`, section "##### ck decide match" (line 273), entry "memory budget MEMORY.md ratchet" (line 281): **no rule matched**.
- Other ids surfaced in the same run: G-040 (new-project scaffolding; not touched, existing repo), G-003 (never delete unmerged files; not touched, nothing deleted), G-034 (games tests; N/A). Owner-brief ids G-036 (independent work in parallel; not touched), G-041, G-042 (Allure/HTML-mock; N/A).
- No active rule is contradicted by this plan.

## Phase 0: Design precheck
**Prior searches (same file, section "=== memory budget context floor", lines 116-129).** `review-record.py rejections search`: 1 hit, `agent-memory-learning` (round 2, REVISE 81), matched on "context, memory"; its findings concern hook-count drift from a new `.py` under `.claude/hooks/` (`gen-docs.py` `_is_helper_module()`). Validated match, not a proof: this plan differs by (a) routing the 52 -> 53 count change through `gen-docs.py`, never by hand (Step 6), and (b) adding no `session-start.sh` op, so no helper-classification path is involved. `knowledge-ledger.py search`: `LEDGER: no match`; a miss is treated as unknown, not as safe.

**Model.** The failure that happened is the user's own memory index (`<config>/projects/<slug>/memory/MEMORY.md`, which lost 21 of 220 lines past the platform cut). It lives OUTSIDE any repo, so no committed baseline can reach it; only a runtime nudge can. The value therefore sits in one file, `.claude/hooks/memory-budget.py` (stdlib, no kit imports, copyable to a user-level hooks dir like `compaction-cadence.py:26-28`), plus two registry rows. In-repo memory files do not carry the risk: `.claude/agent-memory/*/MEMORY.md` are 2-7 lines each and root `CLAUDE.md` is already bounded by `src/claudekit/context_floor.py:43,103` (chars x4). So no ratchet, no baseline, no CI step in this plan.

**Collision with `plan-context-budget-gate.md`.** That plan measures a live transcript (PreToolUse blocking). This one measures one static file. Shared touch points only: `dispatch-registry.json`, `README.md`/`docs/HOOKS.md`/`AGENTS.md` counts, `CHANGELOG.md`. Land sequentially; re-run `python3 scripts/gen-docs.py` after whichever merges second.

**Facts verified (this revision, by reading the worktree).** SessionStart/Stop rows are wired directly in `settings.json`, not via dispatch; `tests/test_settings_registry_parity.py:57-70` fails on any registry row neither wired nor `docs_only`, and unions in `tests/fixtures/owner_settings_pending.json` (currently `{}`). `settings.json` anchors: SessionStart block starts line 232; its `compaction-cadence` row is line 265 and `team-session-start` is line 274; the `compaction-cadence` row at line 285 is under **PreCompact** (line 279), not SessionStart; Stop block starts line 290 and `team-event-log.py --stop` is line 341. `dispatch-registry.json`: SessionStart list opens line 99, `team-session-start` is its last row at line 104; Stop list opens line 110, `team-event-log --stop` is its last row at line 117 (no trailing comma on either, so the previous row needs one). Hook output channels: SessionStart `additionalContext` reaches the model (`compaction-cadence.py:187-205`); stderr from an advisory hook is transcript-only (`compaction-cadence.py:23-24`), so Stop uses `systemMessage` JSON (rendering unconfirmed; owner probe).

## Overview
Add advisory hook `.claude/hooks/memory-budget.py`: on SessionStart it warns the model, and on Stop the user (only when the index grew this session), before the 200-line / 25 KB cut silently drops the tail of `MEMORY.md`. A `--probe` CLI reports which memory dir it resolved so a silent no-op is diagnosable. Add retirement guidance to `docs/LEARNING_LOOP.md`.

## Scope
- **In Scope:** the hook + `--probe`; two registry rows; pending-settings fixture entries; behavioural tests; fail-open lint allowlist; one docs section; generator-owned count refresh; CHANGELOG and `.ai` notes.
- **Out of Scope:** `settings.json` edits (owner-only); `CLAUDE.md` edits; the ratchet, baseline, `scripts/check-memory-budget.py` and CI step (P6b, Deferred); checks on project/user `CLAUDE.md` (root is bounded by the context floor); auto-trimming anyone's MEMORY.md (report only); the `continuous-learning` SKILL.md edit (guidance lives in `docs/LEARNING_LOOP.md`); `ck doctor` integration (the `--probe` CLI is the self-check; a doctor line would touch `src/claudekit/`).

## Prerequisites
- Worktree `/Users/omarmokhtar/IdeaProjects/claudekit-ce-p6-memory-budget` on `ce/p6-memory-budget`; this plan reviewed and recorded (plan-gate).
- Agreed rules: see "Agreed rules checked" (none matched).

## Implementation Steps

### Step 1: Create the hook (`memory-budget.py`)
- **File:** `.claude/hooks/memory-budget.py`
- **Action:** Create (stdlib only, py3.9, `#!/usr/bin/env python3`; fail-open `try/except Exception: sys.exit(0)` on the hook path only; the `--probe` path reports errors).
- **Description:** One module, functions each <=50 lines, constants only at module level.
- **Details:**
  - Constants: `INDEX_CUT_LINES = 200`, `INDEX_CUT_BYTES = 25000` (platform cut; byte-exactness UNVERIFIED so it is one named constant), `WARN_PCT = int(env CK_MEMORY_WARN_PCT or 80)` (warn at 160 lines / 20,000 B).
  - `measure(path) -> (lines, bytes)` via `read_bytes()`, `lines = len(data.splitlines())`. `level(lines, bytes) -> "ok"|"warn"|"over"`: over = `lines > cut_lines or bytes > cut_bytes`; warn = `>= WARN_PCT%` of either.
  - `find_memory_dir(payload) -> (path|None, source)`: `CK_MEMORY_DIR` env first (source `env`); else `dirname(payload["transcript_path"])/memory` if that dir exists (source `transcript`); else `(None, "none")`. UNVERIFIED that every Claude Code version co-locates them; no cwd-slug derivation (unreliable).
  - Hook mode (`--event SessionStart|Stop`, or `hook_event_name` from stdin JSON; arg wins; other event -> exit 0 silent): SessionStart prints `{"hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":text}}` when `<memdir>/MEMORY.md` is warn/over, and records `{session_id: [lines, bytes]}` in `CK_MEMORY_STATE_DIR` (default `tempfile.gettempdir()/claudekit-memory-budget-<uid>`, so no repo `.gitignore` change; keep last 200 sessions) file `state.json`. Stop prints `{"systemMessage":text}` only if the index is warn/over AND grew since that session's snapshot; no snapshot -> silent. Text states lines/bytes vs cut, how many lines are NOT loaded when over, and points to `docs/LEARNING_LOOP.md` "Keeping MEMORY.md under the cut". Evidence for the model, never a command to delete memories.
  - Hatch: `CK_MEMORY_BUDGET=off` -> exit 0 silent.
  - **Self-check (silent-no-op fix):** `--probe [--memory-dir DIR]` (no stdin needed; `--memory-dir` overrides `CK_MEMORY_DIR`). Prints one line `memory-budget: dir=<path|NOT FOUND> source=<env|flag|transcript|none> lines=<n> bytes=<n> level=<ok|warn|over>` (and `--json` for the same fields). Exit 0 when a `MEMORY.md` was found and measured; exit 3 when the dir or file is not found, with a hint to set `CK_MEMORY_DIR`. Hook mode stays silent on not-found (fail open); the probe is how an owner confirms it is not a silent no-op.
- **Done when:** `python3 .claude/hooks/memory-budget.py --probe --memory-dir <tmp>` prints the line above and exits 0/3 as stated, and a piped SessionStart payload behaves as described (~30 min; split 1a measure+levels, 1b hook mode, 1c probe if preferred).

### Step 2: Registry rows
- **File:** `.claude/hooks/dispatch-registry.json`
- **Action:** Modify
- **Details:** add a comma after the `team-session-start` row (line 104) and append to `events.SessionStart` `{"id": "memory-budget", "file": "memory-budget.py", "runner": "python3", "tier": "advisory", "matcher": "", "args": ["--event", "SessionStart"]}`; likewise after the `team-event-log` row (line 117) append to `events.Stop` the same with `"--event", "Stop"`. Advisory only (clamped; cannot block). No `docs_only` rows: wiring goes through the pending fixture (Step 3).
- **Done when:** `pytest tests/test_settings_registry_parity.py -q` green after Step 3 (~5 min).

### Step 3: Pending owner wiring fixture
- **File:** `tests/fixtures/owner_settings_pending.json`
- **Action:** Modify (currently `{}`)
- **Details:** `{"SessionStart":[{"matcher":"","hooks":[{"type":"command","command":"bash -c 'ROOT=\"${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel 2>/dev/null || pwd)}\"; python3 \"$ROOT/.claude/hooks/memory-budget.py\" --event SessionStart'"}]}],"Stop":[ ...same with --event Stop... ]}`. Command shape copied from `settings.json:274` (SessionStart `team-session-start`) and `settings.json:341` (Stop `team-event-log --stop`); `_row_is_wired` needs the file name and each `--event` in the command (`test_settings_registry_parity.py:41-50`). After the owner applies the entries, trim the fixture back to `{}` (`test_pending_entries_absent_from_settings`).
- **Done when:** parity tests green (~5 min).

### Step 4: Behavioural tests
- **File:** `tests/test_memory_budget_hook.py` (Create; <=200 lines; subprocess style of `tests/test_compaction_cadence.py:28-49`; every test names the mutation that turns it red; force `ECC_HOOK_PROFILE` and `CK_MEMORY_STATE_DIR` per test)
- **Tests:** (1) 220-line / 27 KB index on SessionStart -> `additionalContext` states 220 lines, that 20 are NOT loaded, and names the guidance doc (mutation: change `INDEX_CUT_LINES` => RED); (2) 120 lines of 220 B (under 200 lines, over 25,000 B) -> byte-driven "over" (mutation: drop the bytes clause); (3) 150 lines -> silent; (4) 170 lines -> warn text says not yet truncated (mutation: `WARN_PCT` 80->100); (5) memory dir found via `transcript_path` sibling `memory/` and via `CK_MEMORY_DIR`; neither -> hook silent exit 0; (6) Stop nudges only when the index grew since SessionStart in the same session, silent when unchanged, silent with no snapshot, `systemMessage` shape (mutation: nudge unconditionally); (7) malformed stdin, unreadable file, unknown event -> exit 0 silent (fail open); (8) `CK_MEMORY_BUDGET=off` silent; (9) state written only under `CK_MEMORY_STATE_DIR`; (10) `--probe` with a found dir prints `dir=<path> source=flag ... level=...` exit 0; with no dir prints `NOT FOUND` and exits 3, while the same inputs in hook mode exit 0 silent (mutation: make probe exit 0 on not-found); `--json` fields match; (11) registry carries SessionStart and Stop rows with tier `advisory` and `--event` args (mirrors `test_context_budget_gate.py:1039` style).
- **Done when:** `python3 -m pytest tests/test_memory_budget_hook.py -q` green, and the named mutants applied one at a time turn the matching test red (~30 min).

### Step 5: Fail-open allowlist
- **File:** `tests/test_silent_failure_lint.py` (add `".claude/hooks/memory-budget.py"` to the advisory fail-open allowlist near line 49, with the same one-line reason as its neighbours).
- **Done when:** `pytest tests/test_silent_failure_lint.py tests/test_hook_delivery.py -q` green (~10 min).

### Step 6: Docs and generator refresh
- **Files:** `docs/LEARNING_LOOP.md` (new short section "Keeping MEMORY.md under the cut": Claude Code loads only the first 200 lines / ~25 KB of an index; one-line entries <=150 chars; detail goes in topic files the index links to; retire stale entries by merging or deleting; the hook warns at 80%; `inbox --accept` appends an index line each time, so prune as you accept; run `python3 .claude/hooks/memory-budget.py --probe` to confirm the hook finds your memory dir).
- **Generator-owned counts:** run `python3 scripts/gen-docs.py` (never hand-edit; hard rule 8): expected hook count 52 -> 53 and reachable 49 -> 50 in `README.md`, `AGENTS.md:7`, `docs/HOOKS.md:3-4`; the diff in those three files is whatever the generator emits.
- **Done when:** `python3 scripts/gen-docs.py --check` and `python3 scripts/gen-registry.py --check` exit 0 (~15 min).

### Step 7: CHANGELOG, maintainer notes, owner handoff
- **Files:** `CHANGELOG.md`, `.ai/SESSION_STATE.md`, `.ai/CHANGELOG_AI.md`
- **CHANGELOG `[Unreleased]` / Added:** "Memory budget: advisory hook `memory-budget.py` (SessionStart/Stop) warns before Claude Code's 200-line / ~25 KB MEMORY.md cut, which silently drops the rest of an oversized index; `--probe` confirms which memory dir it resolved; retirement guidance in `docs/LEARNING_LOOP.md`. Wiring in `settings.json` is an owner step." Under Changed: hook count 52 -> 53.
- **Owner handoff (report, do not do):** apply the two entries in `tests/fixtures/owner_settings_pending.json` to `.claude/settings.json` (`!` command), trim the fixture to `{}`, run `python3 .claude/hooks/memory-budget.py --probe` (expect `dir=` on the real user memory dir, exit 0), then in a fresh session over a >=160-line `CK_MEMORY_DIR` confirm the SessionStart text reaches the model and the Stop `systemMessage` renders.
- **Done when:** entries present; full DoD command list passes (~10 min).

## Testing Strategy
Behavioural subprocess tests only (Step 4); parity tests cover registry-vs-settings (Steps 2-3). Full gate: `python3 -m pytest tests/ -q`, `ruff check src/ tests/ scripts/ .claude/operations/scripts/`, `mypy`, `gen-docs --check`, `gen-registry --check`, `gen-model-policy --check`, `scripts/check-context-floor.py --check`, `shellcheck install.sh .claude/hooks/*.sh`, `ck doctor --strict`.

## Rollback Plan
`/rollback` to the `ck-checkpoint/<epoch>` tag before the first edit. Runtime kill-switch without a revert: `CK_MEMORY_BUDGET=off`; or the owner removes the two settings entries (the hook is advisory and inert if unwired). Deleting the hook requires also removing the two registry rows (parity test).

## Risk Assessment
- **Low:** advisory-only hook, fail-open, writes only its state file under a temp dir; stdlib; no CI change.
- **Medium:** (a) hook-count drift (prior rejection `agent-memory-learning`): named 52->53 / 49->50, routed through `gen-docs.py`. (b) Merge collisions with `plan-context-budget-gate` and other P-packages on `dispatch-registry.json`, `CHANGELOG.md`, counts: sequence merges, re-run `gen-docs.py` after the second. (c) The nudge is advisory and the incident file is never gated; by design (no repo can hold it). (d) Silent no-op if Claude Code does not co-locate the transcript and `memory/`: mitigated by `--probe` (exit 3, names the fix `CK_MEMORY_DIR`) and the owner handoff step.
- **High:** none identified.
- **UNVERIFIED:** (1) exact byte semantics of the platform cut (25,000 vs 25 KiB); one named constant. (2) Stop `systemMessage` rendering; fallback is stderr (transcript-only), one line of code. (3) Root `CLAUDE.md` edit skipped on purpose: it is gated at chars x4 vs 31,000 (`context_floor.py:43,103`) and adding a line risks tipping the floor; discoverable from `docs/LEARNING_LOOP.md`. (4) Whether plan-gate classes `.claude/hooks/*.py` as Tier 3 by path; harmless either way because the `Files:` list is complete.

## Deferred (P6b: shrink-only ratchet)
Not built here: `scripts/check-memory-budget.py`, a committed baseline JSON, ratchet tests (`--init/--check/--ratchet/--raise`), a `.gitignore` line and a `ci.yml` step (about 6 more files). Evidence that would justify it: an in-repo memory file (`.claude/agent-memory/*/MEMORY.md`) observed at or above 100 lines, or an in-repo file that actually lost content to a cut, or the root `CLAUDE.md` growing in steps the context floor does not catch. Today the agent-memory files are 2-7 lines each and root `CLAUDE.md` is already bounded by `context_floor.py:43,103`. The earlier P6 draft (18 files) is the starting design if the evidence appears.

## Code Quality
- `memory-budget.py` — single responsibility: measure one index file against fixed cut points; hook mode only formats and emits; `--probe` only reports resolution.
- New cases are added by: a row in a `TARGETS` table (label, path resolver, cut), not an if/elif edit (one row today).
- Limits: functions <=50 lines, complexity <=10, <=5 params, nesting <=4; no module-level mutable state (constants only; state is a file under `CK_MEMORY_STATE_DIR`); test file <=200 lines.
- Over-limit functions touched: none (new file; `dispatch-registry.json` is data).
