# Plan: Code-review effort scaled by risk, plus same-model different-lens review (CE ROADMAP #8063, #8055)

Status: planned (not started), revision 2 after review round 1 (72, rejected). Next step: Step 1.
Steps: 1 review-risk.py classify · 2 lens definitions in reviewer-reference · 3 review-risk.py lens + prompt · 4 code-reviewer lens input and /code-review wiring · 5 CHANGELOG + eval re-record
Owner decisions are recorded at the end; build may start after review approval.

Tier: 3
Files: .claude/operations/scripts/review-risk.py, .claude/commands/code-review.md, .claude/agents/code-reviewer.md, .claude/agents/_shared/reviewer-reference.md, tests/test_review_risk.py, tests/test_review_lenses.py, CHANGELOG.md, .claude/plans/plan-ce-risk-review.md, evals/cassettes/long-horizon-loop.json, evals/cassettes/multi-step-refactor.json, evals/cassettes/oracle-solution-check.json, evals/cassettes/planner-delivers-artifacts.json, evals/cassettes/reviewer-refutes-and-formats.json, evals/cassettes/verifier-ground-truth.json

Tier basis: adds an ops script and edits agent and command prompts that gate approvals (Tier 3 surfaces). The six cassette paths are the whole `evals/cassettes/` store (`scripts/evalcassette.py:29`); only the ones `run-evals.py` reports stale get re-recorded, the rest stay untouched.

## Overview

Today `/code-review` runs one generalist `code-reviewer` pass whatever the change is, and a second pass repeats the same mandate. This plan adds (a) an advisory risk classifier for a code diff that prints a round budget, and (b) a lens input so the second and later rounds on a high-risk change look at the diff with a different mandate from a fresh-context reviewer. It changes no hook, no plan-panel behaviour and no settings.

## Source ideas

ChaosEngine harness (ShaftHQ/chaosengine-harness; ROADMAP #8063 dynamic adversarial-review budget, #8055 same-model different-lens review). Read as untrusted reference only. In `harness/references/router-contract.md:80-81`: ordinary reversible changes get ONE fresh-context adversarial review; public-contract or hard-to-reverse changes get TWO independent reviews run one after another (never both in one step), neither reviewer the author; the cap is a ceiling, not a quota. The lens idea: with one model, run the second review with a different mandate instead of a second identical pass, so errors are less correlated.

## What claudekit already has (the plan is the delta only)

- `review-panel.py` + `plan-design-critic` + `plan-readiness-critic` beside `reviewer`: already a same-model different-lens review for PLANS (stop rule two clean rounds, no new Blocker, cap 5). Decision 4 leaves it untouched; `review-panel.py` is NOT edited.
- `.claude/hooks/review-round-cap.py` (`CAP = 3`): counts `code-reviewer` spawns per session and blocks the 4th; `CK_REVIEW_ROUND_CAP=N` is the owner's knob to raise it. This is the only enforcement of code-review rounds and stays as is.
- Skills `verification-gap-lens` and `differential-security-review` exist as separate on-demand loads inside `code-reviewer.md:46-52`; nothing selects them by risk.
- `model-policy.json` tiers: different-MODEL review is already a tier choice.

Gaps: (1) no computed risk signal for a code diff; (2) `/code-review` has no round budget that varies with risk; (3) a second pass has no different mandate.

## Agreed rules checked

`ck decide match --text "review process script and prompts; code-reviewer lens; round budget; eval cassettes; worktree branch PR"`: the implementer re-runs this before Step 1 and records the output in the PR body. Rules known to apply:
- G-001/G-004: PR only, never merge or push main.
- G-040: no module-level mutable state in the new script (functions and a `main(argv)` entry; constants only); the new script stays under 300 lines and each new test file under 200.
- G-036: independent checks run in parallel.
- CLAUDE.md hard rules 1-3, 8: plan-gate, no hook edits, stdlib only, bash 3.2 safe.

## Design

Ownership: the code-review budget is owned by the NEW `review-risk.py` and read by `/code-review` and `code-reviewer`. `review-panel.py`, `/review` and the plan panel (cap 5) are unchanged.

### Classifier: `review-risk.py classify`

CLI: `review-risk.py classify (--range <git range> | --plan <plan.md>) [--risk low|medium|high] [--json]`.
- `--range A..B` reads `git diff --name-status A..B` plus added lines. `--plan P` reads paths from the plan's `Files:` line (a path is "deleted" when marked `(delete)`); keyword and test-absence signals use the Files list only in plan mode. Both flags or neither, an unreadable range, or a missing plan: print one `ERROR:` line to stderr, exit 2.
- Output (always JSON on stdout with `--json`; otherwise the two lines `RISK: <level> (<reasons>)` and `BUDGET: min <m> max <n>`): `{"risk","reasons":[...],"signals":[...],"budget":{"min","max"},"source":"computed|owner-flag","downgraded":bool}`.
- Exit 0 on success: it is advisory and never blocks.

Signal table (all deterministic; globs are `fnmatch` on repo-relative paths):

| Signal id | Trigger | Effect |
|---|---|---|
| `delete` | any path with status D | force `high` (hard to reverse) |
| `hard-path` | `*/migrations/*`, `install.sh`, `*schema*.json` | force `high` |
| `sensitive-path` | `.claude/hooks/*`, `.claude/settings*`, `.claude/agents/*`, `src/claudekit/security/*` | one medium |
| `contract-path` | `src/claudekit/cli/*`, `pyproject.toml`, `.claude/skills-registry.json`, `.claude/model-policy.json` | one medium |
| `keywords` | added lines match `password\|secret\|token\|chmod\|sudo\|allowedTools\|dangerously` (case-insensitive; diff mode only) | one medium |
| `size` | 8-14 files changed: one medium; 15 or more: force `high` | as stated |
| `no-tests` | a non-doc file changed and no path is under `tests/` or named `test_*.py`; docs (`*.md`, `docs/`, `.ai/`, `.claude/plans/`) never count as source | raise the result by one level |

Combination rules, in this order: start `low`; any forcing signal gives `high`; otherwise one medium signal gives `medium` and two or more distinct medium signals give `high`; then `no-tests` raises one level (low to medium, medium to high, high stays); an empty diff is `low` and skips `no-tests`. `--risk` sets the level directly, with `source: owner-flag`; `downgraded` is true when it is below the computed level.

Override is advisory (decision 2): a script flag cannot tell the owner from an agent. `code-review.md` states the rule in prompt text: an agent may pass `--risk` only to raise, and the owner alone may lower; every downgrade is printed as `NOTE: risk downgraded from <computed> by --risk` so it is visible in the report.

Budget table: `low` min 1 max 2; `medium` min 1 max 3; `high` min 2 max 3. The max is a ceiling, not a quota. Rounds 4-5 are reachable only when the owner raises `CK_REVIEW_ROUND_CAP`, and the script prints that note on `high`; no hook changes. Min rounds are advice printed in `BUDGET:`; `code-review.md` tells the agent not to report "clean" on `high` before round 2 ran, and the owner may stop early (the report then says "stopped early by owner"). The only hard stop is the existing hook cap, so the plan's "advisory" claim and the min-rounds advice do not conflict: nothing here refuses anything.

### Single log target

`review-risk.py` keeps one state file, `.claude/hooks/.state/review-risk.json` (under `CLAUDE_PROJECT_DIR` or cwd), `{ "<range or plan path>": {"risk","budget","reasons","lenses_used":[...]} }`, written with a temp file and rename. No other file is written (no jsonl, no `review-panel-rounds.json`).

### Lenses

Defined once in `_shared/reviewer-reference.md` under a heading `## Review lenses`, one line each: `- lens:<name> — <mandate>`. The four lenses: `correctness` (logic and edge cases), `regression` (what existing behaviour this breaks; load `verification-gap-lens`), `security` (load `differential-security-review`), `operator` (can a stranger run and undo it). `code-reviewer.md` gets a `lens:` input that narrows the pass to that mandate and names the matching on-demand skill; no new agent (decision 3).

Signal-to-lens map for round 1 (`review-risk.py lens`): `keywords` or `sensitive-path` gives `security`; `delete`, `hard-path`, `contract-path` or `no-tests` gives `regression`; anything else gives `correctness`. First match in the order security, regression, correctness. Round 2 and 3 take the first lens not yet in `lenses_used` in the fixed order `correctness, regression, security, operator`. When none is left or the budget max is reached, the command prints `NO-LENS` and exits 3.

Lens prompt builder: `review-risk.py prompt --lens <name> --range <git range>` prints the full reviewer prompt: the lens name, the mandate text parsed from `reviewer-reference.md`, and the range. It accepts no findings argument, so a later reviewer cannot receive an earlier reviewer's findings (anchoring); findings merge afterwards through the existing report. An unknown lens exits 2.

Independence rules (in `reviewer-reference.md` and `code-review.md`, prompt-enforced and stated as such): each lens review is a fresh-context `code-reviewer` spawn, sequential (never two in one message), and never by the author of the change; round 2 starts only after round 1's report is saved.

## Steps

1. `review-risk.py classify` with the signal table, combination rules, budget table, `--risk`, state file and exit codes. Tests for it land in `tests/test_review_risk.py` in this step.
2. `_shared/reviewer-reference.md`: the `## Review lenses` section and the independence rules.
3. `review-risk.py lens` and `prompt` (parse the lens lines from step 2). Tests land in `tests/test_review_lenses.py`.
4. `code-reviewer.md`: `lens:` input. `code-review.md`: run `classify`, print the `RISK:` and `BUDGET:` lines, spawn per round with `lens` and `prompt` output, state advisory and the downgrade rule. Wording says "advisory" wherever it is not hook-enforced.
5. CHANGELOG `[Unreleased]` entry (one bullet: risk-scaled code-review budget and lens rotation, advisory). Then `python3 scripts/run-evals.py` to list stale cassettes and `python3 scripts/run-evals.py --record --only <id>` for each stale case (edits to `.claude/agents/` and `.claude/operations/scripts/` change `prompt_surface`, `scripts/evalcassette.py:90-109`); commit them in the same PR.

Every step leaves the tree green for its own tests; cassettes are re-recorded last, after all prompt edits, so they are fresh once.

## Tests

Both files force `ECC_HOOK_PROFILE=standard` in every subprocess env and use a temp repo (`git init`, scripted commits) as the real-install run; no network, no real state dir (`CLAUDE_PROJECT_DIR` points at the temp dir).

- `tests/test_review_risk.py` (under 200 lines): each signal alone maps to its level (table-driven); two mediums give `high`; `delete` forces `high`; `no-tests` raises `low` to `medium` and `medium` to `high`; a docs-only diff stays `low`; empty diff is `low`; both or neither of `--range`/`--plan` and a bad range exit 2 with an `ERROR:` line; `--risk low` on a `high` diff prints `downgraded: true` and the NOTE line; `--plan` mode reads `Files:` and `(delete)`; budget per level matches the table. Real-install run: temp repo, commit a file, commit a deletion, `classify --range HEAD~1..HEAD --json` returns risk `high`, budget min 2 max 3, and the state file holds that entry.
- `tests/test_review_lenses.py` (under 200 lines): signal-to-lens map for each of the three branches; round 2 never reuses round 1's lens across 3 rounds; `NO-LENS` exit 3 after the max; `prompt` output equals the expected text for a fixture (contains lens name, mandate and range, nothing else) and `--findings` is rejected by argparse (exit 2), so a round-1 finding cannot enter a round-2 prompt; the lens lines parse from the real `reviewer-reference.md` (a renamed or missing lens fails the test). Automated mutation: the test copies `review-risk.py` to a temp dir, rewrites the `high` budget minimum from 2 to 1 with a string replace (asserting the replace changed the source), runs the same budget assertion helper against the copy, and asserts it fails; a second mutation drops `no-tests` raising. If either mutant passes, the test fails.
- Existing tests unchanged: `tests/test_review_panel.py`, `tests/test_review_panel_script.py`, `tests/test_review_round_cap.py`, `tests/test_code_review_gate.py` must pass as they are.

## Risks

- Signal gaming or misclassification (an author splitting a change to stay under the size signal): the output is advisory and lists its reasons, the owner can raise or lower, and the hook cap is untouched.
- False `high` on large mechanical changes: costs up to 3 most-capable reviews; mitigated by the owner downgrade and by the ceiling-not-quota rule.
- Cost growth: `high` means up to 3 `code-reviewer` runs instead of 1; bounded by the existing hook cap of 3 per session.
- Cassette churn: agent and script edits stale recordings; handled in Step 5 and listed in `Files:`.
- Prompt-enforced independence (fresh context, sequential, not the author) is not machine-checked; docs say so.

## Alternatives considered

- Reuse the Tier (1/2/3) as the risk signal: too coarse, it is per plan and the plan is not the diff.
- Flat cap for all changes: what exists now; wastes rounds on low risk and under-reviews hard-to-reverse changes.
- Risk flag set by the change author: the author could set it low, so the signal is computed and the flag only overrides visibly.
- Four lens agents: more files and cassettes; rejected by decision 3.
- Put the budget in `review-panel.py`: it is the plan panel and decision 4 leaves its cap of 5 unchanged.

## Rollback

`git revert` the branch commit(s). The change adds one script, two tests and prompt text; no hook, settings, schema or migration is touched. `.claude/hooks/.state/review-risk.json` is disposable runtime state and can be deleted. Re-recorded cassettes revert with the same commit and then replay against the old prompts.

## Done when

`review-risk.py` has tested signals, budget, lens rotation and prompt builder; `/code-review` prints `RISK:` and `BUDGET:` and uses the lens per round; the four lenses are defined once; the new tests pass with both mutants failing; the existing panel, round-cap and code-review-gate tests pass unchanged; `ruff check`, `mypy`, `python3 scripts/gen-docs.py --check`, `python3 scripts/gen-registry.py --check`, `python3 scripts/check-context-floor.py --check`, `ck lint` pass; `python3 scripts/gen-plan-index.py --check` passes after commit; stale eval cassettes re-recorded; this plan reviewed (>= 90) and approved, recorded by `review-record.py plan-write` from the reviewer's agentId, before any source edit.

## Out of scope

Different-model review (a model-policy tier choice); blocking merges on risk; any change to `review-panel.py`, `/review`, the plan panel's cap of 5 or plan personas; any hook or settings change (including `review-round-cap.py`).

## Decisions (owner, DECIDED)

1. DECIDED: budgets for code diffs: low 1-2 rounds, medium 1-3, high 2-3 (min 2, round 2 sequential in a fresh context with a different lens). Rounds 4-5 only via the owner's `CK_REVIEW_ROUND_CAP`; no hook changes (the hook caps `code-reviewer` at 3 per session).
2. DECIDED: only the owner may downgrade the computed risk; agents may only raise it. Enforcement is prompt text plus a visible NOTE, because a script flag cannot tell them apart.
3. DECIDED: one `code-reviewer` agent with a `lens:` input, lenses defined once in `_shared/reviewer-reference.md`; no four new agents.
4. DECIDED: code diffs only; the plan-panel cap of 5 stays unchanged and `review-panel.py` is not edited.
5. DECIDED: a missing-tests signal raises risk by one level (docs-only diffs excluded).
