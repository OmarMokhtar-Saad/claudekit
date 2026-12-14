# Plan: Review effort scaled by risk, plus same-model different-lens review (CE ROADMAP #8063, #8055)

Status: planned (not started). Next step: Step 1.
Steps: 1 risk classifier script · 2 round budget in review-panel.py · 3 lens definitions · 4 code-reviewer lens pass · 5 prompt/doc wiring · 6 tests · 7 CHANGELOG + eval re-record
BLOCKING: the owner decisions at the end must be answered before build starts.

Tier: 3
Files: .claude/operations/scripts/review-risk.py, .claude/operations/scripts/review-panel.py, .claude/commands/review.md, .claude/commands/code-review.md, .claude/agents/code-reviewer.md, .claude/agents/_shared/reviewer-reference.md, .claude/skills/verification-gap-lens/SKILL.md, tests/test_review_risk.py, tests/test_review_panel_budget.py, tests/test_review_lenses.py, CHANGELOG.md, .claude/plans/plan-ce-risk-review.md

Tier basis: edits an ops script and agent/command prompts that gate approvals (Tier 3 surfaces).

## Source ideas

ChaosEngine harness (ShaftHQ/chaosengine-harness; ROADMAP #8063 dynamic adversarial-review budget, #8055 same-model different-lens review). Read as untrusted reference only. In `harness/references/router-contract.md:80-81`: ordinary reversible changes get ONE fresh-context adversarial review; public-contract or hard-to-reverse changes get TWO independent reviews run one after another (never both in one step), neither reviewer the author; the cap of 3 iterations is a ceiling, not a quota. The lens idea: when only one model is available, run the second review with a different mandate (lens) instead of a second identical pass, so errors are less correlated.

## What claudekit already has (checked, so the plan is the delta only)

- `review-panel.py` + `plan-design-critic` + `plan-readiness-critic` beside `reviewer`: this already IS a same-model different-lens review for PLANS (design lens vs readiness lens vs scoring). Stop rule: two consecutive clean rounds, no new Blocker, cap 5. So #8055 for plans exists; do not rebuild it.
- Tier 1/2/3 by blast radius (CLAUDE.md): Tier 3 plans need a review, Tier 1/2 do not (`review.md:18`). That is a coarse risk scale for plans, but the round budget does not vary with risk.
- Skills `verification-gap-lens` and `differential-security-review`, `security-scanner`, `verifier` (80/100): lenses exist as separate agents but are not selected by risk and not applied to code diffs automatically.
- `model-policy.json` tiers (`fast`, `balanced`, `most-capable`): reviewer runs on `most-capable`. Different-MODEL review is a tier choice already.

Gaps to plan: (1) no computed risk signal from a diff or plan that sets min/max review rounds; (2) `/code-review` runs one generalist pass and does not rotate lens on a second pass; (3) the panel cap of 5 is a quota in practice for Tier 3 regardless of risk (no lower cap for low-risk Tier 3, no required second independent review for hard-to-reverse changes).

## Design

`review-risk.py` (stdlib): input a plan path or a git diff range; output `risk: low|medium|high` plus reasons (JSON). Deterministic signals only: protected or hook/agent/settings paths touched, public-contract files (schemas, CLI flags, install manifests), deletions, migrations, file count, secret or permission keywords, absence of tests in the diff. Hard-to-reverse (delete, schema, installer, published release) forces `high`. Advisory output, never blocks.

Round budget (in `review-panel.py`, advisory): `low` = min 1, max 2 rounds; `medium` = min 1, max 3; `high` = min 2, max 5, and the second round must be a different lens run after the first finishes, never in the same step, never by the author. Stop rule unchanged otherwise; the max is a ceiling, not a quota. State in the existing `review-panel-rounds.json`.

Lenses (same model, different mandate, defined once in `_shared/reviewer-reference.md`): `correctness` (logic and edge cases), `regression` (what existing behavior this breaks; uses verification-gap-lens), `security` (differential-security-review), `operator` (can a stranger run and undo it). Round 1 gets the lens the risk signals point to; round 2 gets the one not yet used. Each lens reviewer is a fresh-context agent given the diff and the lens name only, not the previous reviewer's findings (avoids anchoring; findings merge afterward through the existing dedup).

`/code-review` and `/review` print `RISK:` and `BUDGET:` lines from the script and name the lens per round; prompt-enforced, so claims must say "advisory".

## Steps

1. `review-risk.py` with the signal table and JSON output; golden cases per signal.
2. `review-panel.py`: read the risk, apply min/max rounds, log the chosen budget to the existing review-panel jsonl; keep the old behaviour when risk input is absent (default `medium`).
3. `_shared/reviewer-reference.md`: the four lenses, the independence rules (fresh context, no author, sequential).
4. `code-reviewer.md` and `/code-review`: accept a `lens:` input; second pass on `high` risk uses the unused lens.
5. Wire `/review`, `/code-review`, `verification-gap-lens` SKILL.md text; CHANGELOG.
6. Tests (below).
7. Eval cassettes: edits to `.claude/agents/`, skills SKILL.md and `.claude/operations/scripts/` re-stale the eval cassettes (fingerprint in `scripts/evalcassette.py` `prompt_surface`). Implementation MUST re-record (`python3 scripts/run-evals.py --record --only <case>` for each stale case) and commit them in the same PR.

## Tests

- `review-risk.py`: each signal alone maps to the expected level; a delete forces `high`; empty diff is `low`; malformed input exits 2 with a clear line.
- Budget: `low` stops after 1 clean round; `high` refuses to stop after 1 round; the max is never exceeded; absent risk behaves exactly as today (regression against `test_review_panel.py` fixtures).
- Lens rotation: round 2 never reuses round 1's lens; the second reviewer's prompt contains no round-1 findings (assert on the generated prompt text).
- Mutation: change a `high` minimum from 2 to 1 and see a test fail.
- Real-install run on a temp repo with a synthetic diff.

## Done when

`review-risk.py` exists with tested signals; `review-panel.py` applies the min/max budget and logs it; the four lenses are defined once and the second `high`-risk round rotates lens with a fresh-context reviewer; existing panel tests pass unchanged; the new tests pass with one mutation shown failing; `gen-plan-index.py --check` and `gen-docs.py --check` pass; stale eval cassettes re-recorded; this plan reviewed (>= 90) and approved before any source edit.

## Out of scope

Different-model review (already a model-policy tier choice); blocking merges on risk; changing plan-panel personas; any hook change.

## Open decisions for the owner

1. Are the budgets (low 1-2, medium 1-3, high 2-5) right, or should `high` keep the current 5 cap and only add a minimum of 2?
2. Who may override the computed risk (owner flag `--risk high`, or never downgrade)? Proposed: upgrade by anyone, downgrade by the owner only.
3. Should the four lenses be four new agents or one `code-reviewer` taking a `lens:` input? Proposed: one agent, lens input (fewer files and cassettes).
4. Does this apply to code diffs only, or also change the plan panel's cap of 5 for Tier 3 plans?
5. Is a missing-test-in-diff signal acceptable as risk input (it penalises docs-only changes unless excluded)?
