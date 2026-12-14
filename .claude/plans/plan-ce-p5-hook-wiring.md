# Plan: P5 Hook wiring - inventory completeness and a declared fail-closed event set

**Status:** PLANNED 2026-12-13 (not reviewed, not executed). Next step: Step 1.
**Tier:** 2 (two new test files, one edited test, docs only; NO hook, dispatcher, registry or settings file is edited)
**Branch:** ce/p5-hook-wiring (worktree claudekit-ce-p5-hook-wiring, from origin/main)

Files: tests/test_hook_inventory.py, tests/test_fail_closed_events.py, tests/test_structure.py, .claude/hooks/README.md, docs/HOOKS.md, .ai/HOOKS.md, .ai/SESSION_STATE.md, .ai/BACKLOG.md, CHANGELOG.md, .claude/plans/plan-ce-p5-hook-wiring.md

Step line map: Step 1 (A1) l.60 | Step 2 (A2) l.70 | Step 3 (B1) l.80 | Step 4 (B2) l.92 | Step 5 (docs) l.103 | Validation l.118

## Goal

Close what is genuinely still open in P5: (a) a hook file can neither be unreachable nor registered-but-missing without a failing test, with every inert hook carrying a machine-checked reason; (b) the set of events where a crashing hook BLOCKS is declared in one place, derived from the dispatcher, and proven against the real registry.

## Phase 0 - design precheck (Tier 2 summary)

Data model: three registration surfaces carry hook wiring - `.claude/settings.json` commands, `.claude/hooks/dispatch-registry.json` rows (PreToolUse only goes through `dispatch.sh`), and agent frontmatter `hooks:` blocks (`plan-design-critic.md:11-24`, `plan-readiness-critic.md`). Wrapper hooks resolve a further tier (`file-guard-gate.sh` -> `file-guard.sh`, `injection-scan-gate.sh` -> `prompt-injection-scanner.sh`, `session-start.sh` -> `session-memory-context.py`). The value of this change sits in `tests/` and prose, which is where the checks live; no hook file carries it, so no Tier 3 file is touched. Prior searches (`review-record.py rejections search`, `knowledge-ledger.py search`) could NOT be run from this planner session (no shell tool): UNVERIFIED, implementer runs both with "hook registry fail closed inventory" before Step 1 and names any hit in the review.

## Context summary - what is ALREADY DONE (evidence, so nothing is rebuilt)

- loop-detect is wired: `.claude/settings.json:188-189` (PostToolUse), `dispatch-registry.json:91`, `.ai/HOOKS.md:64`. Only `.ai/SESSION_STATE.md:17-19` is stale (still says `loop-detect.py` "(unwired)" and "NO owner settings rows applied (... loop-detect, post-edit-diagnostics ...)"; settings.json:124 also now carries `untrusted-ingest-gate`, :197-198 `post-edit-diagnostics`, :237/:349/:361/:372 `reflection-gate`).
- Reachability direction hook-file -> wired is DONE: `tests/test_structure.py:204-392` `TestHookWiringIsHonest` (published set from `gen-docs._hook_files`, settings + registry + agent-frontmatter + wrapper-resolved, `UNWIRED` = {auto-checkpoint.sh, check-comment-replacement.sh, post-implement.sh}, ghost and shrink guards). Wrapper/library helpers are excluded structurally by `gen-docs._is_helper_module`.
- Registration -> file exists is DONE for registry rows and settings.json/templates: `tests/test_settings_registry_parity.py:81-84` and `tests/test_hook_behavioral_coverage.py:58-60` (settings regex `\.claude/hooks/...`). `docs_only` rows are validated at `test_settings_registry_parity.py:73-78`.
- Dispatcher error path (PreToolUse), audited from `.claude/hooks/dispatch.sh` and `lib.sh:91-97`:
  - handler rc not in {0,2} -> `ck_decision_from_exit` `*) printf '2'` (lib.sh:94-95) = ERROR; blocking tier -> merged >=2 -> `exit 2` (dispatch.sh:370-380). Pinned by `test_dispatch_merge.py:154-179` (rc 1,3,42,124,127) plus fail-open mutant at :201.
  - missing handler file -> rc 127 (dispatch.sh:310-313); unreadable registry -> exit 2 (:191-197); resolver rc!=0 -> exit 2 (:289-297); missing lib.sh -> exit 2 (:174-180); unknown/absent event -> exit 2 (:113-118,:161-166); abort/signal -> EXIT panic trap (:120-131). Tests: `test_dispatch_merge.py:182,191,372,407,1123,1157`.
  - `advisory` rows are clamped to ADVISE (lib.sh:117-124): a crashing advisory hook is deliberately allowed.
  - Malformed payload: per-hook policy `tests/test_failure_policy.py:24-35` (4 fail-open-by-design, 2 shrink-only `UNRESOLVED_FAIL_OPEN` = panel-guard, team-edit-gate), prose `.claude/hooks/README.md:123-136`.
- Prior plans `plan-enforcement-trio.md` (EXECUTED 2026-08-24, file-guard allowlist / gates) and `plan-hook-live-findings.md` (EXECUTED 2026-08-24, four hook scripts + one test) do not cover wiring inventory or event-level fail policy; nothing to build on beyond the tests above.

## Gaps found (this plan's scope)

1. Agent-frontmatter hook commands are NOT checked for an existing file, and they are the one surface that fails OPEN when the file is missing: the command is `[ -f "$f" ] || f=<~/.claude-kit fallback>; [ -f "$f" ] || exit 0; exec python3 "$f"` (`plan-design-critic.md:15`). A renamed `panel-format-check.py` silently disarms the critic guard with every test green. The owner pending fixture `tests/fixtures/owner_settings_pending.json` is likewise not checked for existing files.
2. `UNWIRED` reasons live in code comments (`test_structure.py:227-234`), not as data; there is no required reason per inert hook, and non-script files in `.claude/hooks/` (config.json, output-filters.json, README.md, dispatch-registry.json) are not inventoried, so a stray new file type is invisible.
3. `blocking_events: ["PreToolUse"]` (`dispatch-registry.json:49`) is decorative: nothing reads it; `dispatch.sh:113-118` hard-codes the arm. The fail-closed event set is therefore declared nowhere that a test ties to behavior. `test_the_known_event_list_matches_the_registry` (:1157) ties only the KNOWN set, not the BLOCKING subset.
4. No test proves, against the REAL registry rows (not synthetic handlers), that crashing each blocking PreToolUse handler yields exit 2 - a mis-typed tier/matcher/args on a real row would be missed.
5. Events not routed through the dispatcher (Stop, SubagentStop, PostToolUse, ...) are invoked directly by settings.json; a Python hook crash there is exit 1 = host non-blocking = ALLOW. This is the correct choice for telemetry but is declared only for reflection-gate malformed payloads (README:133-134). `docs/HOOKS.md:25-27` still says "`exit 2` is not honoured on them", contradicting `dispatch-registry.json:42-44` (honoured on PreToolUse, Stop, SubagentStop).
6. No per-handler timeout exists (`dispatch.sh:64-75`, BACKLOG `.ai/BACKLOG.md:657-665`): a hung blocking guard stalls rather than blocks; `settings.json` has no `"timeout"` key (grep: none). Host behavior on timeout (documented as a non-blocking error = allow) is UNVERIFIED here. Not fixed by this plan - see Decisions.

## Declared fail-closed event set (decision recorded by this plan)

- FAIL_CLOSED = {PreToolUse}: every handler on it goes through `dispatch.sh`; a blocking-tier crash / missing file / signal / unreadable registry blocks.
- FAIL_OPEN, each with a stated reason: PostToolUse and PostToolUseFailure (the tool already ran; telemetry/rewrite), UserPromptSubmit and SessionStart (a crashed advisory must not wedge a session), PreCompact (blocking semantics unverified, `dispatch-registry.json:44`), Stop and SubagentStop (exit 2 is honoured, but a crashed reflection check must not trap the operator in an un-endable turn - README.md:133-134).
- Rule for future events: the set `FAIL_CLOSED | FAIL_OPEN` must equal the registry's event keys, so adding an event forces an explicit decision.

## Implementation steps

### Phase A - inventory completeness (~25 min)

**Step 1 (A1) - `tests/test_hook_inventory.py` (new).**
Pure helper functions taking the tree root as a parameter (so mutants can run on a tmp copy), then tests:
- `agent_frontmatter_hook_files(agents_dir)`: for each `.claude/agents/*.md` frontmatter with a `hooks:` block (same extraction idiom as `test_structure.py:309-319`), return every `$CLAUDE_PROJECT_DIR/.claude/hooks/<name>` token. Test: each exists in `.claude/hooks/`.
- `test_pending_fixture_hook_files_exist`: every `.claude/hooks/<name>` in `tests/fixtures/owner_settings_pending.json` exists.
- `test_hooks_dir_has_no_unclassified_file`: classify every entry in `.claude/hooks/` into exactly one of REGISTERED/WRAPPED/AGENT (derived: registry + settings + frontmatter + the wrapper tier via `TestHookWiringIsHonest._wrapper_resolved` imported by path-load like `_gen_docs`, or re-derived), HELPER (lib.sh, plan-lib.sh, reflection.py, dispatch.sh, dispatch_resolve.py), DATA (config.json, output-filters.json, dispatch-registry.json, README.md), INERT (from the dict in Step 2). Anything else fails by name. This is the "registered or declared retired-with-reason" gate in one place, including non-script files.
- Mutants (same idiom as `test_hook_behavioral_coverage.py:74-76`): inject a fake unregistered `zz-new-hook.py` name into the classifier input -> reported; point a frontmatter fixture at a missing file -> reported; remove a registry row for a real hook in a tmp copy -> reported.
Done when: `python3 -m pytest tests/test_hook_inventory.py -q` passes and each mutant test fails when its guard line is deleted (check once by hand).

**Step 2 (A2) - `tests/test_structure.py:226-235` (edit).**
Change `UNWIRED` from a set to a dict `{name: reason}` (reasons = the three existing comment texts: opt-in material promoted from templates/hooks in task 008 batch 1; same for check-comment-replacement; post-implement.sh ships unwired, invoked by workflow `code-review.md:70`). Adjust set-algebra uses to `.keys()` at the lines that do `UNWIRED & ...` / `UNWIRED - ...` (:336, :352, :361, :367, :376; `in` and `len` already work on a dict). Add `test_every_inert_hook_has_a_reason` (non-empty string). Step 1 reads this dict for INERT. No behavior change otherwise.
Done when: `python3 -m pytest tests/test_structure.py -q -k HookWiring` passes with the same test count + 1.

### Phase B - fail-closed event set (~35 min)

**Step 3 (B1) - `tests/test_fail_closed_events.py` (new), declaration tests.**
- Constants `FAIL_CLOSED = {"PreToolUse"}` and `FAIL_OPEN = {event: reason}` (reasons as listed above).
- `test_declared_sets_cover_registry_events`: `FAIL_CLOSED | FAIL_OPEN.keys() == set(registry["events"])` and the two are disjoint.
- `test_declared_set_matches_registry_blocking_events`: `FAIL_CLOSED == set(registry["blocking_events"])` (makes the currently decorative key load-bearing without editing the registry).
- `test_declared_set_matches_the_dispatcher_case_arms`: parse the `case "$EVENT" in` block (regex as `test_dispatch_merge.py:1167`), collect arms containing `EVENT_BLOCKING=1; EVENT_KNOWN=1`; equals `FAIL_CLOSED`. Mutant: tmp copy of dispatch.sh with `PostToolUse` moved to a blocking arm -> test fails.
- Behavior: for each event in FAIL_OPEN present in the dispatcher's known list, run the dispatcher in a sandbox with one crashing blocking-tier handler registered on that event -> rc 0 (surfaced to hooks.log, not blocked; dispatch.sh:382-386); for FAIL_CLOSED the same setup -> rc 2. Sandbox helper copied inline from `test_dispatch_merge.py:54-95` (dispatch.sh, lib.sh, dispatch_resolve.py + registry); do not import from that test module.
Done when: file passes; the case-arm mutant and an "event added to registry but not declared" mutant both fail.

**Step 4 (B2) - same file, real-registry crash matrix.**
Parametrize over every `tier == "blocking"` row of the real `PreToolUse` registry and crash modes {`exit 1`, `exit 127`, self-`kill -9` (rc 137), for `.py` rows an uncaught `raise`}: in a tmp sandbox write a registry containing ONLY that row (copied verbatim: id, file, runner, tier, matcher, args), replace its handler file with the crasher, send a payload whose `tool_name` is the first alternative of the row's matcher (`Bash` when the matcher is empty, with a harmless `command`), `ECC_HOOK_PROFILE=standard` set explicitly. Assert rc 2 and `BLOCKED` or the row id in stderr. Controls: same row with handler `exit 0` -> rc 0; same crasher with the row's tier flipped to `advisory` -> rc 0 (proves the assertion discriminates and the clamp is the only thing allowing it). Expected cost: ~14 blocking rows x 4 modes, each a sub-second bash run.
Done when: matrix passes on the real registry; flipping `*) printf '2'` to `printf '0'` in a tmp copy of lib.sh (reuse the anchor from `test_dispatch_merge.py:204`) fails the matrix.

### Phase C - docs and records (~20 min)

**Step 5 - prose (no counts edited; counts stay generator-owned).**
- `.ai/SESSION_STATE.md:17-19`: replace the stale "(unwired)" / "NO owner settings rows applied" wording with current wiring (loop-detect `settings.json:188`, `dispatch-registry.json:91`; post-edit-diagnostics `settings.json:197`; untrusted-ingest-gate `settings.json:124`; reflection-gate Stop/SubagentStop/SessionStart/PostToolUseFailure applied); add a short dated 2026-12-13 entry on top for P5 with the declared fail-closed set and the open decisions. Do not touch the older dated blocks beyond lines 17-19.
- `docs/HOOKS.md:25-28`: correct "`exit 2` is not honoured on them" to: honoured on Stop and SubagentStop (invoked directly, not through the dispatcher), non-dispatched events fail open on a crash by design; link the new test.
- `.claude/hooks/README.md:123-136` (Failure policy): append a "By event" table (FAIL_CLOSED / FAIL_OPEN with reasons) that matches the test constants; keep the existing hook ids that `test_failure_policy.py::test_readme_documents_failure_policy` greps for.
- `.ai/HOOKS.md:99-101`: the "Template hooks (`templates/hooks/`)" heading is stale (those files live in `.claude/hooks/`, UNWIRED); fix wording only.
- `.ai/BACKLOG.md:657-665`: add one sentence under the dispatch timeout item: event-level fail policy now declared in `tests/test_fail_closed_events.py`; timeout remains open.
- `CHANGELOG.md` `[Unreleased]`: "Added: hook inventory gate (agent-frontmatter and pending-fixture hook paths must exist; every file in .claude/hooks/ classified; inert hooks carry reasons) and a declared fail-closed event set proven against the real dispatch registry. Fixed: stale loop-detect/wiring notes in SESSION_STATE; docs/HOOKS.md exit-2 claim."
Done when: `gen-docs.py --check` and `check-context-floor.py --check` pass and the README table equals the test constants (Step 3 includes a test that every FAIL_OPEN event name appears in README.md's Failure policy section).

## Testing strategy

Behavioral over structural: Steps 3-4 execute the real `dispatch.sh` in a sandbox and assert exit codes (0/2 only); Step 1 mutants prove each guard can fail. ECC_HOOK_PROFILE forced explicitly in every subprocess. No network, no new dependency, bash 3.2-safe fixtures, stdlib only.

## Validation commands

```bash
python3 -m pytest tests/test_hook_inventory.py tests/test_fail_closed_events.py tests/test_structure.py tests/test_settings_registry_parity.py tests/test_failure_policy.py tests/test_dispatch_merge.py tests/test_hook_behavioral_coverage.py -q
ruff check tests/test_hook_inventory.py tests/test_fail_closed_events.py tests/test_structure.py
mypy
python3 scripts/gen-docs.py --check
python3 scripts/check-context-floor.py --check
python3 scripts/gen-plan-index.py --check   # post-commit
python3 -m pytest tests/ -q                  # full suite before commit
```

## Rollback

All changes are additive tests plus prose. `git revert` the commit; Step 2 is the only edit to an existing test (set -> dict) and reverts cleanly. No settings, registry or hook file changes, so no installed-tree migration.

## Risks

- Step 2 touches `TestHookWiringIsHonest` set algebra; a missed `.keys()` raises TypeError, caught at once by the targeted run.
- Step 4 runtime: ~56 subprocess runs; kept under a few seconds because the sandbox registry has one row. If slow, drop the `.py` raise mode (covered by exit 1).
- A real blocking row with a `command_matcher` is rejected by the resolver (exit 3 -> exit 2) which would make the matrix pass for the wrong reason; the control (`exit 0` handler -> rc 0) catches that.
- Wrapper-tier reachability is re-derived or loaded from `test_structure.py` by path; if that coupling is brittle, Step 1 re-derives it (small regex) instead of importing.
- UNVERIFIED: prior-art searches (see Phase 0); Claude Code's behavior on hook timeout and on exit 1 for Stop hooks is taken from the repo's own docs, not measured here.
- Blast radius: no GOD-NODE touched (project-graph not consulted; only tests and prose are written).

## Agreed rules checked

`ck decide match` could not be run (no shell). Rules supplied in the brief: G-036 (independent work in parallel) - Steps 1-2 and 3-4 are independent and can run in parallel subagents, touching disjoint files; G-040 (new projects) - not a new project; G-041/G-042/G-034 - not touched. No rule contradicted. Hard rule 8 (counts via gen-docs) honored: no count edited by hand.

## Decisions for the owner (not decided by this plan)

1. Per-handler timeout for blocking rows only (`timeout_s` in the registry, python3 process-group kill, explicit opt-out for pre-commit/pre-push which are advisory). Tier 3, changes `dispatch.sh`; separate plan. Until then a hung blocking guard stalls rather than blocks.
2. `panel-guard` and `team-edit-gate` still exit 0 on malformed stdin (`test_failure_policy.py:32`). Fix to fail closed, or keep in the shrink-only baseline? Tier 3 edit to two hooks; not done here.
3. Stop/SubagentStop stay FAIL_OPEN on crash (this plan's recommendation). Routing them through a dispatcher to fail closed risks an un-endable turn.
4. Owner-only settings steps (NONE are required by this plan). Optional: add `"timeout": <seconds>` to the `dispatch.sh PreToolUse` entry (`.claude/settings.json:96-98`); host semantics on timeout UNVERIFIED, so verify before relying on it. Also `delegate-nudge`, `memory-first` and `untrusted-ingest-gate` are registered both through the dispatcher (`dispatch-registry.json:75-77`, `--dispatched`) and directly (`settings.json:105-124`); confirm the double registration is intended.
