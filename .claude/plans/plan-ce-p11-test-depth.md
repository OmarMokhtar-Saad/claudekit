# Plan: P11 Test depth by risk

Status: planned (not started). Next step: Step 1.
Steps: 1 TDD skill table (SKILL.md ~L277-310) · 2 tester.md (L43-47) · 3 writing-plans SKILL.md (L22-24) + planner-reference.md (L44-46) · 4 reviewer-reference.md (L71-74) · 5 new test file (text + real-install check) · 6 CHANGELOG · 7 .ai state files + gates.
BLOCKING: the three owner decisions at the end must be answered before build starts.

Tier: 2
Files: .claude/skills/test-driven-development/SKILL.md, .claude/agents/tester.md, .claude/skills/writing-plans/SKILL.md, .claude/agents/_shared/planner-reference.md, .claude/agents/_shared/reviewer-reference.md, tests/test_test_depth_by_tier.py, CHANGELOG.md, .ai/SESSION_STATE.md, .ai/CHANGELOG_AI.md, .claude/plans/plan-ce-p11-test-depth.md

Tier basis: 6 prompt/doc files + 1 new test + CHANGELOG, no security/schema surface (CLAUDE.md "Tiers by blast radius" = Tier 2, parent writes the plan, planner only above 5 files). If the reviewer wants Tier 3 treatment because the files are `.claude/` corpus, the `Files:` list above is already complete.

## Agreed rules checked
`ck decide match` was run by the main session (Phase 0, output in /Users/omarmokhtar/IdeaProjects/claudekit/.claude/plans/phase0-chaosengine-2026-12-13.txt L220-245): no active rule applies to this work. G-034 (games tests) matched on keywords only and applies to games, not claudekit. G-041, G-042, G-040, G-036: not touched (prompt text and one pytest file; no Allure, UI, new project). The plan contradicts no rule.

## Design precheck (Phase 0)
Model: the repo already has ONE risk scale, the Tier 1/2/3 "blast radius" scale in CLAUDE.md "Token & Model Policy" (Tier 1 one file/no API/security/schema; Tier 2 several files/no security/schema; Tier 3 security, migrations, >15 files). Every plan already carries a `Tier:` line (writing-plans SKILL.md L22, reviewer pre-validation reviewer.md L114). So test depth should be a function of that existing line, not a new "risk level" vocabulary. The value sits in four files that decide what tests get written: the TDD skill (tester loads it, tester.md L21), tester.md itself, the plan Testing Strategy template (planner-reference.md L44), and the reviewer's "can this test fail" step (reviewer-reference.md L71). verification-gap-lens has no risk or depth concept (it asks one question about gaps, SKILL.md L15-23); it is reused as the proof method for the regression pin, not extended. Model covers those files; no design defect.

Prior searches: done by the main session in Phase 0 (same output file as above). Rejection hits are keyword overlap only. One relevant lesson, from e2e-lane-a: "mutation-proof overclaim". This plan therefore names the exact mutant it applies (Step 5), requires the test to be re-run after the mutant is reverted, and records the failing output in the commit message, instead of claiming the test "binds" in general.

## Overview
Add a risk-to-depth rule: test depth is chosen from the plan's existing Tier, bumped one level for public-API or novel changes. One canonical table lives in the test-driven-development skill; the other three places carry a one-line rule plus a pointer, so there is exactly one table to keep correct (CLAUDE.md: no near-duplicate assets).

Canonical table (goes in the TDD skill, Step 1):

| Test-depth tier | Minimum tests |
|---|---|
| Tier 1 (one file, no API/security/schema) | Targeted unit test of the changed behavior; bug fix adds its regression test |
| Tier 2 (several files, no security/schema) | Tier 1 + integration/behavioral test that runs the real hook/CLI/endpoint and asserts the outcome |
| Tier 3 (security, schema/migration, >15 files) | Tier 2 + negative/abuse cases, invariants (idempotence, round-trip, no-state-leak), a regression pin per known-bad input, all 8 edge cases |
| Prompt/doc-only (explicit exemption, any tier) | No unit tests (no code path). The behavior under test is what an agent actually loads: a check that the shipped/installed artifact carries the text, plus a text-presence pin |

The last row is an explicit, named exemption, not a loophole: it applies only when the diff has no executable code. This plan is in that row (corpus text), and satisfies it with Step 5's real-install check.

Bump rule: test-depth tier = plan Tier, plus one (max 3) if the change alters a public API/contract (CLI flags, hook I/O, file formats, registry shape) or is novel (no sibling pattern in the repo). A change touching a security or data surface is Tier 3 by definition. The bump affects test depth only; process tier (plan/reviewer requirements) is unchanged.

Regression pin definition: a test that fails when the fix or guard is reverted, proven by the "Proving a check binds" step in `.claude/skills/verification-gap-lens/SKILL.md` (L67-85 region), not by assertion alone.

## Scope
In: the four places above, a structural test pinning the single table and pointers, CHANGELOG. Out: changing the Tier definitions, verification-gap-lens, coordinator routing, agent descriptions (context-floor budget untouched), reviewer.md (12135/12400 byte ceiling in tests/test_agent_prompt_size.py L27 leaves no room, so the reviewer rule goes in reviewer-reference.md, which has no ceiling), planner.md (9779/10000, same reason).

## Prerequisites
Worktree /Users/omarmokhtar/IdeaProjects/claudekit-ce-p11-test-depth on ce/p11-test-depth. Baseline: `python3 -m pytest tests/test_008_b3c5_tdd_fold.py tests/test_agent_prompt_size.py -q` green.

## Implementation Steps

### Step 1: Canonical table in the TDD skill
- **File:** .claude/skills/test-driven-development/SKILL.md
- **Action:** Edit
- **Details:** Insert a `## Test Depth by Tier` section immediately before `## Required Test Types` (L277) containing the table, bump rule, and regression-pin definition above. Qualify the existing text without renaming headings (tests/test_008_b3c5_tdd_fold.py L42-43 pins `Required Test Types` and `The 8 Edge Cases That Must Be Tested`): change `### Integration Tests (Always Required)` (L284) to `### Integration Tests (Required from Tier 2)`; leave `### Unit Tests (Always Required)` (L279); add one sentence under L297 "Every feature must have tests for:" -> "Tier 3: all eight. Tier 1-2: those the change can reach; list the skipped ones with why." Keep file well under the 500-line ceiling used for skills.
- **Done when:** `grep -n "Test Depth by Tier\|Required from Tier 2" <file>` shows both; tdd_fold test passes (~10 min)

### Step 2: tester.md Phase 2
- **File:** .claude/agents/tester.md
- **Action:** Edit
- **Details:** After L46 (`- Prioritize: critical paths first, ...`) add: `- Set depth from the change's Tier (plan Tier line, or blast radius if none), +1 for public API or novel code: see "Test Depth by Tier" in the test-driven-development skill. State the chosen depth in the handoff.` Do not copy the table. Leave the scoring formula (L79-100) alone.
- **Done when:** the line exists once; `test_tester_actually_loads_the_skill` still passes (~5 min)

### Step 3: Plan Test section (two files)
- **Files:** .claude/skills/writing-plans/SKILL.md, .claude/agents/_shared/planner-reference.md
- **Action:** Edit both
- **Details:** writing-plans item 5 (L23) becomes: `**Verification Strategy** - How to confirm the plan succeeded; names the test-depth tier (plan Tier, +1 for public API/novel) per "Test Depth by Tier" in test-driven-development`. planner-reference `## Testing Strategy` template (L44-46) gains a first bullet: `- Depth: Tier <1/2/3> (+1 because <public API / novel / no>) -> <tests this tier requires>`. Pointers only, no table (planner.md is near its ceiling and is not touched).
- **Done when:** both greps match; `python3 -m pytest tests/test_agent_prompt_size.py -q` green (~10 min)

### Step 4: Reviewer checklist item
- **File:** .claude/agents/_shared/reviewer-reference.md
- **Action:** Edit
- **Details:** In Step 2 item 4 (L71-74), after the "Can this test fail?" paragraph add: `Depth check: the Testing Strategy must meet the floor for the plan's Tier (+1 public API/novel), per "Test Depth by Tier" in test-driven-development. A Tier 3 plan with no negative/abuse case or regression pin, or a Tier 2 plan with unit tests only, is [MAJOR]; a Tier 1 plan is not penalised for lacking integration tests.` Do not touch reviewer.md or the scoring tables.
- **Done when:** grep for "Depth check" returns 1 hit; `tests/test_review_panel.py` and `test_agent_prompt_size.py` green (~5 min)

### Step 5: Structural test
- **File:** tests/test_test_depth_by_tier.py (new)
- **Action:** Create
- **Details:** Parametrized, no loops in bodies. Literals are the exact table text from Step 1: the row prefixes `Tier 1 (one file`, `Tier 2 (several files`, `Tier 3 (security`, `Prompt/doc-only (explicit exemption`.
  (a) The TDD skill contains each of those four row prefixes plus `regression pin` and `negative/abuse`.
  (b) Each of tester.md, writing-plans SKILL.md, planner-reference.md, reviewer-reference.md contains the section name `Test Depth by Tier`.
  (c) Single source: across those five files the string `Tier 3 (security` occurs exactly once (in the TDD skill).
  (d) No new scale: the five files do not contain `risk level` or `risk tier`.
  (e) The `Required Test Types` and `The 8 Edge Cases That Must Be Tested` headings still exist.
  (f) Behavioral (the plan's own exemption row): install the kit into a temp git project with the same `_install` recipe as tests/test_skill_roles.py L291-296 (`install.sh --full --yes .`, copy the helper and its `ENV`), then assert the INSTALLED `.claude/skills/test-driven-development/SKILL.md` contains the four row prefixes and the INSTALLED `.claude/agents/tester.md`, `.claude/agents/_shared/reviewer-reference.md` contain `Test Depth by Tier`. This is what an agent actually loads, so it catches a file that exists in the source tree but is not shipped. Prompt wording itself cannot be executed; state that in the docstring.
  Mutation proof (exact mutants, each run once and then reverted): M1 delete the `Test Depth by Tier` pointer line from reviewer-reference.md -> expect (b) and (f) to fail; M2 rename the row `Tier 3 (security` in the TDD skill to `Tier 3 (sec` -> expect (a) and (c) to fail. After reverting, re-run the file and confirm green. Claim only these two mutants; no broader "the test binds" claim.
- **Done when:** `python3 -m pytest tests/test_test_depth_by_tier.py -q` green; M1 and M2 each fail the named assertions; re-run after revert is green; the failing output of both mutants is pasted in the commit message (~20 min)

### Step 6: CHANGELOG and gates
- **File:** CHANGELOG.md
- **Action:** Edit
- **Details:** Under `## [Unreleased]` (L13) add `### Test depth by risk`: "Test depth now follows the plan's existing Tier (plus one for public-API or novel changes): Tier 1 targeted unit, Tier 2 plus integration/behavioral, Tier 3 plus negative/abuse cases, invariants and a regression pin. One table in `test-driven-development`; tester, writing-plans, the planner template and the reviewer depth check point to it. Integration tests are no longer 'always required' for one-file changes."
- **Done when:** entry present (~5 min)

### Step 7: Maintainer state files and gates
- **Files:** .ai/SESSION_STATE.md, .ai/CHANGELOG_AI.md
- **Action:** Edit both (CLAUDE.md "Docs": update before ending a work period)
- **Details:** Append one short entry to each: P11 test depth by risk, branch ce/p11-test-depth, what changed (four assets point to one table in test-driven-development), the open owner decisions. Locate the existing entry format with `grep -n "^## \|^### " <file> | head` first and match it; do not hand-edit counts.
- **Done when:** both files carry the entry; every command under Validation commands passes (~10 min)

## Testing Strategy
- Depth: Tier 2, falling under the "Prompt/doc-only" exemption row of the new table (no executable code in the diff; not a public-API change, not novel: mirrors tests/test_008_b3c5_tdd_fold.py). The rule's own requirement for that row is met by Step 5: text-presence pins (a-e) plus a real-install behavioral check (f) on what an agent loads. No unit/integration tests exist to write because there is no code path.
- New: tests/test_test_depth_by_tier.py as in Step 5, with mutants M1 and M2 and their failing output in the commit message.
- Existing that must stay green: test_008_b3c5_tdd_fold.py, test_agent_prompt_size.py, test_review_panel.py, test_skill_roles.py, test_registry_drift.py, test_fleet_skill_phase_a.py.

## Validation commands
```
python3 -m pytest tests/test_test_depth_by_tier.py tests/test_008_b3c5_tdd_fold.py tests/test_agent_prompt_size.py tests/test_review_panel.py -q
python3 -m pytest tests/ -q
ruff check src/ tests/ scripts/ .claude/operations/scripts/
python3 scripts/gen-docs.py --check
python3 scripts/gen-registry.py --check
python3 scripts/gen-model-policy.py --check
python3 scripts/check-context-floor.py --check
```
gen-docs/gen-registry/context-floor should be unaffected: no counts, frontmatter descriptions or CLAUDE.md change. Run them anyway.

## Rollback Plan
`git revert` the single commit (prompt text and one new test only; no state, no schema, no hook). Nothing in installed trees depends on it until the owner releases.

## Risk Assessment
- **Low:** doc/prompt edits; headings pinned by tests are unchanged.
- **Medium:** weakening existing discipline. "Always Required" integration tests become Tier 2+; a one-file Tier 1 change can ship with a unit test only. Mitigation: the bump rule (public API/novel +1) and "security/data = Tier 3 by definition" close the likely hole; owner decision below.
- **Medium:** agents may apply the Tier from the wrong source. Mitigation: tester says "plan Tier line, or blast radius if none".
- **Low:** byte ceilings. reviewer.md/planner.md deliberately untouched (265 and 221 bytes of headroom); only uncapped reference files grow.
- Prior-search match (Phase 0, main session): keyword overlap only; the e2e-lane-a "mutation-proof overclaim" lesson is addressed by naming mutants M1/M2 exactly and re-running after revert.
- UNVERIFIED: plan-gate classification of `.claude/` files as Tier 3 was not checked, hence the full `Files:` list. The real-install test (f) runs install.sh and takes longer than a unit test; if too slow for the suite, keep it as the one slow test, do not drop it.

## Code Quality
- tests/test_test_depth_by_tier.py: single responsibility, pins that one table exists and is referenced.
- New cases added by: a table row in the TDD skill, not a new section elsewhere.
- Limits: test functions ≤50 lines, parametrized, no loops/branches in bodies.
- Over-limit functions touched: none.

## Open decisions for owner (BLOCKING: owner answers before build)
1. BLOCKING: Accept demoting "Integration Tests (Always Required)" to "from Tier 2"? (Plan assumes yes.)
2. BLOCKING: Should public-API/novelty bump test depth only (planned) or also the process tier?
3. BLOCKING: Is the "Prompt/doc-only" exemption row acceptable in the table, or should every change carry code-level tests? (Plan assumes the row stays, with the real-install check.)
(The .ai state-file question is resolved: Step 7 updates both in this branch.)
