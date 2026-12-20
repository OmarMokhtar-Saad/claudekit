# Plan: audit follow-ups 2026-12-20 (F9 planner model, F3 implementer scope, F8b reviewer rounds)

Status: ready for review (Tier 3 path: planner -> reviewer -> recorded approval -> main/plan-implementer edits)
Next step: Step 1 (plan-implementer.md); steps are independent, order 1-7.
Worktree: /Users/omarmokhtar/IdeaProjects/claudekit-audit-followups (branch fix/audit-followups-1220). Never touch ~/IdeaProjects/claudekit.

Tier: 3 (agent prompts and review-gate behaviour sit under plan-gate; a wrong reviewer rule changes what gets approved)

Files:
- .claude/agents/plan-implementer.md
- .claude/agents/_shared/implementer-reference.md
- .claude/agents/reviewer.md
- .claude/commands/review.md
- .ai/TOKEN_MODEL_POLICY.md
- docs/AGENTS.md
- changelog.d/fix-audit-followups-1220.md
- tests/test_audit_followups_1220.py
- .claude/plans/plan-audit-followups-1220.md

## Agreed rules checked
G-040 (file size, helpers): touched, new test file stays under 200 lines. G-041, G-042 (Allure, HTML mocks), G-034, G-036: not touched. G-010 / G-019 (no cap stops work, buttons): NOT touched; they belong to F8a/d/e in agent-config (hook side), out of scope here. `ck decide match` and the Phase 0 `review-record.py rejections search` / `knowledge-ledger.py search` could not be run (no Bash in this planning run): UNVERIFIED, the reviewer should run them.

## Phase 0: design precheck
Model: the agent-file `model:` line is a **ceiling**, not a promise. The generator `scripts/gen-model-policy.py` derives it from `.claude/model-policy.json` (planner = `most-capable` tier, line 137-141), and the user-level hook `agent-model-clamp.py` (agent-config, `/Users/omarmokhtar/IdeaProjects/agent-config/accounts/personal/hooks/agent-model-clamp.py`) lowers a spawn to the session tier when the session is below the declared tier. The three fixes live in prompt text (plan-implementer.md, reviewer.md, review.md) plus its shared reference; the planner "fix" is documentation, because the value is in the clamp, which this repo does not own.

## Overview
1. F9: keep `planner.md:6 model: opus`; document that declared model = ceiling and actual = min(declared, session tier). Fix the one stale doc that says the planner is Sonnet.
2. F3: one plan step (or a small related group) per implementer spawn; briefs give `path:a-b` ranges.
3. F8b: reviewer rounds 2+ judge only "prior findings fixed?" and raise no new non-blocking findings; the main checks the round count before preparing a delta.

## F9 decision and evidence (open question, recommendation made)
Evidence it should stay opus:
- `.claude/agents/planner.md:6` `model: opus`; `.claude/model-policy.json:137-141` planner tier `most-capable`, effort high.
- `tests/test_model_policy.py:115` pins `"planner": "opus"`; reviewer moved to most-capable by owner decision 2026-12-09 (`test_model_policy.py:127`).
- `scripts/gen-model-policy.py --check` fails if the line drifts from the policy.
Evidence for why it ran sonnet on 12-19:
- agent-config `agent-model-clamp.py:2-28`, `:120-149` (`clamp`): helpers run at most the session tier; with a Sonnet session and a declared opus, the result is clamped to sonnet. Docstring line 27-28 already says "by design, not a bug (audit 2026-12-20 F9)" and logs declared/session/final in `agent-model-clamp.jsonl`.
So `declared == actual` cannot be restored by editing the line: sonnet in the file would (a) contradict the owner policy and the pinned test, and (b) also lower planners under an Opus session. The Agent call or a default override does not win; the clamp does, and only when session < declared.
OPEN QUESTION for the owner: should planners be Sonnet-capped even in an Opus session? If yes, the change is `model-policy.json` planner `"tier": "balanced"` + `python3 scripts/gen-model-policy.py` + `tests/test_model_policy.py:115` to `"sonnet"` + `docs/AGENTS.md:12`; not planned here because it reverses a standing policy.

## Scope
In: the wording changes below and one new test file. Out: hook code (review-round-guard.py is agent-config), cap behaviour and owner asks (F8a/d/e, F10), `model-policy.json`, `planner.md`.

## Prerequisites
Measured by the main 12-20 on this branch: `wc -c .claude/agents/reviewer.md` = 11393 B (ceiling 12400 in `tests/test_agent_prompt_size.py:27`, headroom 1007 B); the replaced block reviewer.md:74-81 is 713 B, so Step 3's ~1000 B replacement nets ~+300 B -> ~11700 B, under the ceiling. The implementer re-measures after Step 3 and must stay <= 12400 and `grep -c '' .claude/commands/review.md` against `.claude/lint-baseline.json:47` (review.md allowed 130 lines). review.md has 129 lines against its 130 baseline, so Step 4 stays a one-line replacement.

## Implementation steps

### Step 1: plan-implementer.md rule (F3)
File: `.claude/agents/plan-implementer.md`, section `## Rules` (lines 33-42).
Action: insert after line 35 ("Edit only the files listed ...") this bullet:
```
- One task per spawn: your brief names one plan step, or a small related group (at most 3 steps and 5 files). If it hands you the whole plan or more than that, start nothing and return BLOCKED with the step count ("brief too large"). Read the plan only at the `path:a-b` ranges the brief gives (status block plus your steps); if a range is missing, find your step with `grep -n '^### Step'` and read that window. Never read the whole plan, and never re-read a window you already read.
```
Done when: `grep -c 'One task per spawn' .claude/agents/plan-implementer.md` = 1; frontmatter lines 1-11 unchanged.

### Step 2: implementer-reference.md batch cap and brief (F3)
File: `.claude/agents/_shared/implementer-reference.md`.
Action: replace line 25-26 ("- Large plans: batches of at most 5 steps or 10 files per spawn, run sequentially (edits never parallel); the main session verifies each batch (Phase 2c) before the next.") with:
```
- Batches: one step, or a small related group of at most 3 steps and 5 files, per spawn (audit 2026-12-20 F3: implementer runs were the largest cost, median 24 turns, contexts up to 115k); run sequentially (edits never parallel); the main session verifies each batch (Phase 2c) before the next. The brief never carries the whole plan: Scope gives the plan path and one `path:a-b` range per step.
```
Also in the Scope line of the brief template (line 38) change "Read the plan's status block, then only lines <a>-<b> per step." to "Read ONLY these plan ranges: status block <path>:<a>-<b>, then step <S> <path>:<a>-<b>[, step <T> ...]; never the whole plan." Nothing in `tests/` asserts the old "5 steps or 10 files" text (grep done).
Done when: `grep -c '10 files' .claude/agents/_shared/implementer-reference.md` = 0 and `grep -c 'path:a-b' ...` >= 1. `.claude/commands/implement.md` is NOT edited (it points at the reference; its lint baseline is 148 lines).

### Step 3: reviewer.md round rule (F8b)
File: `.claude/agents/reviewer.md`, `## Delta Review Mode`, the "Scope discipline" bullet, lines 74-81 (starts `- **Scope discipline (what makes iterative review converge):** score ONLY the delta, the`, ends `... is how plan-review loops fail to terminate.`).
Action: replace those 8 lines with:
```
- **Round 2+ (what makes review converge):** applies when the message has a DELTA REVIEW MODE block or a `ROUND N` line with N>=2. Judge ONLY whether each prior finding is now fixed (verify in the file), whether a fix was reverted, and problems the delta introduces (a new CRITICAL/MAJOR from the delta still blocks). Raise NO new non-blocking findings: a defect outside the delta, or a pre-existing repo bug the plan does not make worse, is a one-line entry under a `FOLLOW_UPS:` line after ISSUES, not counted in `CRITICAL_MAJOR_COUNT`, never lowering the score. Approve when every prior blocking finding is fixed and nothing new blocks; never move the bar between rounds. The caller checks the round count before it prepares a delta (`/review`).
```
Size rule: after the edit `wc -c .claude/agents/reviewer.md` must be <= 12400 (expected ~11700 from the measured 11393). If over, trim the bullet's wording in place; do not move text to other files and do not raise the ceiling. `FOLLOW_UPS`, `=== REVIEW ===`, `Refute`, `HANDOFF_PROTOCOL.md`, `orchestrated by the command layer` must still be present (`tests/test_agent_prompt_size.py:52-63`).
Done when: `grep -c 'Round 2+' .claude/agents/reviewer.md` = 1, `grep -c 'Scope discipline' ...` = 0, size <= 12400.

### Step 4: review.md main-side round check (F8b)
File: `.claude/commands/review.md`, step 5 bullet at line 56 (`- If CONDITIONAL/REVISE: address issues, edit the plan and re-run `/review` (it scores the whole plan again)`).
Action: replace that ONE line (no new lines, lint baseline) with:
```
   - If CONDITIONAL/REVISE: first read `round` from `.claude/reports/reviews/<plan-slug>.plan.json` (written by `plan-write`; the next review is round+1). At the 3-round ceiling prepare no delta: list the open findings (as the panel `CAP` line below). Otherwise fix the issues, edit the plan, re-run `/review`; from round 2 the reviewer message carries `ROUND N` and the prior findings, and the reviewer judges only whether those are fixed
```
(keep the existing 3-space list indent of neighbouring bullets). Also in the scripted block, `REVIEWER_MSG` (starts line 72) needs no edit: round 1 is the full review. Do not change the CAP/owner-ask wording (F8a, agent-config side).
Done when: `grep -c 'plan.json' .claude/commands/review.md` >= 1, `grep -c 'scores the whole plan again' ...` = 0; `ck lint` shows no review.md baseline growth (UNVERIFIED which lint command; use `python3 -m pytest tests/ -q -k lint` or the repo's `ck lint`).
UNVERIFIED: the exact record filename for a plan; the implementer confirms with `grep -n 'PLAN_RECORD_SUFFIX\|def plan_slug' .claude/operations/scripts/review-record.py` (suffix is `.plan.json`, dir `.claude/reports/reviews`) and corrects `<plan-slug>` wording.

### Step 5: model note in maintainer policy doc (F9)
File: `.ai/TOKEN_MODEL_POLICY.md`: add AFTER the `<!-- CLAUDEKIT:TOKEN-MODEL-POLICY v3 END -->` marker (line 60), as a new section before `## Subagent caps` (never inside the markers; `tests/test_templates_token_policy.py` compares the block):
```
## Declared model is a ceiling (audit 2026-12-20 F9)

An agent file's `model:` line (generated from `.claude/model-policy.json` by `scripts/gen-model-policy.py`) is the highest model that agent may use, not a guarantee. The user-level `agent-model-clamp.py` hook (agent-config) runs a helper at most at the session tier, so a planner declared `opus` runs on Sonnet under a Sonnet session; its log row records declared, session tier and final model. To see what a spawn used, read the subagent meta or `~/.claude/hooks/agent-model-clamp.jsonl`. Do not change the line to match one session: change the policy tier (and `tests/test_model_policy.py`) only by owner decision.
```
Done when: `python3 scripts/gen-docs.py --check` and `python3 -m pytest tests/test_templates_token_policy.py -q` pass.

### Step 6: docs/AGENTS.md planner row
File: `docs/AGENTS.md:12`: `| Planner | `planner.md` | Cyan | Sonnet | READ, WRITE (plans only) |` -> `Opus` (policy: most-capable). Row 13 reviewer is already Opus. Before editing, `grep -rn 'Cyan' tests scripts` to confirm no gate asserts the Sonnet cell (UNVERIFIED); `gen-docs.py` owns counts only.
Done when: `python3 scripts/gen-docs.py --check` passes.

### Step 7: changelog + test
- `changelog.d/fix-audit-followups-1220.md` (format of `changelog.d/fix-ce-stop-hooks-state.md`): `### Changed` with three bullets: plan-implementer takes one step or a small group per spawn and reads plan ranges only; reviewer rounds 2+ judge prior findings only and `/review` checks the round count first; docs now say a declared agent model is a ceiling.
- `tests/test_audit_followups_1220.py` (new, under 200 lines, one `_read` helper): assert (a) plan-implementer.md contains `One task per spawn` and `path:a-b`; (b) implementer-reference.md has no `10 files` and has `at most 3 steps`; (c) reviewer.md contains `Round 2+`, `Raise NO new non-blocking findings` and `FOLLOW_UPS:`; (d) review.md contains `round` + `.plan.json` on the CONDITIONAL/REVISE line; (e) planner.md frontmatter `model:` equals the `most-capable` model in `.claude/model-policy.json` (declared == policy, guards F9 against a hand edit); (f) TOKEN_MODEL_POLICY.md has `Declared model is a ceiling` after the END marker. Prove each by reverting one edit and watching it fail.

## Testing strategy and validation (targeted only; the full suite is the owner's one run)
```
python3 -m pytest tests/test_audit_followups_1220.py tests/test_agent_prompt_size.py tests/test_model_policy.py tests/test_implement_subagent.py tests/test_templates_token_policy.py tests/test_behavior_spec.py tests/test_single_source_contracts.py -q
python3 scripts/gen-model-policy.py --check
python3 scripts/gen-docs.py --check
python3 scripts/check-context-floor.py --check
ruff check tests/test_audit_followups_1220.py
```
No manifest or hash regeneration: agent files are not hashed in a committed manifest (grep for `plan-implementer.md` outside plans/reports/tests found only `docs/AGENTS.md` and `.ai/SESSION_STATE.md`). `.claude/.claudekit-history.json` is install-time history, not edited. Installs copy `.claude/agents` wholesale (`install.sh`), so no template copy exists to change in lockstep (UNVERIFIED: re-grep `templates/` for `reviewer.md` before finishing).

## Rollback
`git checkout -- <the 7 edited files>` and delete the new test and changelog fragment; no state, hooks or settings change.

## Risk assessment
- reviewer.md is at its byte ceiling (12400): mitigated by replace-in-place plus the measure step; do NOT raise the ceiling (owner sign-off needed).
- review.md is at its line baseline: single-line replacement only.
- The round rule keys on a `ROUND N` line the main must send; until the main follows review.md step 5, reviewers still see the DELTA block, which also triggers the rule.
- Tightening the batch cap (5 steps/10 files -> 3/5) means more spawns on big plans but smaller contexts; matches the audit (F3) and the CLAUDE.md "one task per session" line.
- Hub risk: none of the touched files is a code hub; project-graph not consulted (UNVERIFIED).
- F9 might be read as unfixed: the answer is the clamp is intended; the open question above is the only path to "planner = sonnet always".

## Code quality
Prompt text only plus one small test; no module state; no new dependencies.
