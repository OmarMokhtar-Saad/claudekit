# Implementation Plan: plan `reviewer` moves to the most-capable tier (Opus) + measure it

## Status / next step
- **Status:** revised r2 (reviewer r1: REVISE 86; findings applied - see "Revision r2 log")
- **Next step:** Step 1 - plan lines 108-150
- **Step map:** Step 1 (atomic tier flip: policy, literals, prose, all pins) -> 108-150; Step 2 (argparse `--reviewer-model` + record model) -> 151-180; Step 3 (callers pass the flag) -> 181-194; Step 4 (`record-code-review` sidecar + code-review.md) -> 195-250; Step 5 (`rates` report) -> 251-291; Step 6 (changelogs, SESSION_STATE) -> 292-301
- **Step renumbering vs r1:** r1 Step 1+2+3 -> Step 1 (+ the flag parts of old Step 2 -> Step 3); r1 Step 4 -> Step 2; r1 Step 5 -> Step 4; r1 Step 6 -> Step 5; r1 Step 7 tests are now spread over the steps they pin; r1 Step 8 -> Step 6.
- **Open owner decisions:** none (critics stay Sonnet - see Scope)
- **Rebase note:** branch `fix/code-review-gate` (worktree `claudekit-wt-review-gate`) also edits `.claude/commands/code-review.md` (adds Step 2b; file is 138 lines there, 139 here). THIS plan rebases on that branch once it is merged (merge order: gate first). Line budget is carried against both - see Step 4.

Tier: 3

Files:
- `.claude/model-policy.json`
- `.claude/agents/reviewer.md`
- `.claude/commands/review.md`
- `.claude/commands/code-review.md`
- `.claude/agents/coordinator.md`
- `src/claudekit/cli/flow.py`
- `scripts/gen-model-policy.py`
- `.claude/operations/scripts/review-record.py`
- `.claude/knowledge/rejections/README.md`
- `tests/test_model_policy.py`
- `tests/test_behavior_spec.py`
- `tests/test_cli_flow.py`
- `tests/test_rejection_briefs.py`
- `tests/test_review_rates.py`
- `CHANGELOG.md`
- `.ai/CHANGELOG_AI.md`
- `.ai/SESSION_STATE.md`

## Agreed rules checked
Verified by the main session on 2026-12-09: `ck decide match "plan reviewer model opus measurement"` returned
NO rules, so no active agreed rule is touched; the owner decision in the brief (reviewer on most-capable) is
the governing instruction. The implementer re-runs the same command before Step 1 as a cheap hard gate; any
rule it returns stops the plan until cited.
Baseline (same session, same date): `python3 scripts/gen-model-policy.py --check` printed
"Model policy in sync: 24 agent roles." rc=0. Re-run before Step 1 (expect the same) and after it.

## Phase 0 design precheck
Ownership model: `.claude/model-policy.json` is the single source of truth for each role's tier;
`scripts/gen-model-policy.py` writes the `model:` line of every agent file from it; commands and
`flow.py` carry hand-written `--model <vendor>` literals that an audit test
(`tests/test_model_policy.py:507-572`) forces to equal the role's resolved tier. The value of this
change therefore sits in FOUR places, not one: policy json -> reviewer.md (generated), the audit-checked
literal at `review.md:105`, and the un-audited-by-regex but test-pinned default at `flow.py:31`.
Measurement value sits in the verdict record (`review-record.py` `plan-write`), which today stores
`reviewer_role` but NOT the model, and in a post-implement findings channel that does not work today
(see Finding F1). The files covered by this model: all listed in `Files:`.

Prior searches: `review-record.py rejections search` and `knowledge-ledger.py search` still NOT run (the
planner has no Bash). UNVERIFIED - the prior is unknown, not absent; the implementer runs both with the
keywords "reviewer model opus sonnet tier" before Step 1 and names any hit in the Risk Assessment. The local
record store was inspected instead: `.claude/reports/reviews/` holds ~17 historical `*.json` / `*.plan.json`
records (reviewer_role present, no model field).

## Overview
Move `reviewer` from `balanced` (Sonnet) to `most-capable` (Opus) in the policy table, regenerate its
frontmatter, update the two literal call sites and every test/prose pin that says Sonnet. Add forward-only
measurement: record the model per verdict, record post-implement code-review verdicts per plan, and a
`rates` subcommand that reports kickback rate and missed-bug rate split by model. Research basis (owner
brief): a weaker reviewer is the risky case; same-tier fresh-context review is about as good as cross-model
(arXiv 2410.21819, 2610.01471, 2607.21656) - so no cross-model second reviewer is added.

## Scope
- **In scope:** reviewer tier; `/review` + `ck flow` literals; model recorded per verdict; sidecar of
  post-implement code-review verdicts; `review-record.py rates`; tests; changelogs.
- **Out of scope:**
  - Plan critics (`plan-design-critic`, `plan-readiness-critic`) STAY Sonnet/low. The owner approved only
    the reviewer; the critics are advisory (REVIEW_PANEL.md: only `reviewer`'s block is recorded), run
    zero-context at `effort: low`, and run on every `/review`, so tier-up multiplies cost with no gate
    authority. Their test comment "same tier as reviewer" is reworded, the pin stays "sonnet".
  - `verifier` post-implement results (different `DECISION: PASS|RETRY|FAIL` format, no
    `=== REVIEW ===` block) - follow-up, not v1.
  - `.claude/hooks/context-budget-gate.py` and `tests/test_context_budget_gate.py:786-808`: the test builds a
    synthetic contract in `tmp_path` (`contract(tmp_path, "reviewer", ..., model="sonnet")`) and never reads
    the real `reviewer.md`; the escalation rule itself is correct for opus frontmatter (a spawn with
    `model=opus` is then simply "same tier"). Left unchanged on purpose; the docstring is historical. It is
    only RUN in Step 1's done-when, not edited.
  - Backfilling missed-bug history (no data exists, see F1).
  - `docs/AGENTS.md:13`, `README.md:171`, `.claude/agents/QUICK_START.md:15` already say "Opus" for Reviewer;
    they become true, no edit. No component count changes (no new script/agent/command), so no gen-docs change.

## Findings that shape the plan
- **F1 (blocking for the missed-bug metric): `/code-review` Step 5c calls a subcommand that does not exist.**
  `.claude/commands/code-review.md:121` runs `review-record.py record-code-review ...`; the parser in
  `review-record.py:1382-1434` defines only `rejections`, `plan-write`, `plan-check`. The only test
  (`tests/test_rejection_briefs.py:617-627`) greps the doc strings `review-record.py record-code-review` and
  `--only-non-approving`, so it never notices. Consequence: NO post-implement finding has ever been linked
  to a plan. Missed-bug rate has no history; only forward logging is possible. Step 4 implements the
  subcommand and makes it write a non-authorising sidecar.
- **F2:** kickback rate CAN be computed over history today: each plan record keeps `rounds` (capped 20) with
  `decision` per round (`review-record.py:1319-1328`, `ROUND_KEYS` at :78). Pre-change records have no model;
  the report buckets them as `legacy` (policy at the time = Sonnet).
- **F3:** transcripts carry the real model: assistant lines in `subagents/agent-<id>.jsonl` have
  `"model":"claude-..."` (verified in a live transcript). `--from-task` can therefore record the model the
  reviewer ACTUALLY ran on (truth), while `--from-review` paths take an asserted `--reviewer-model`.
- **F4 (flag semantics, r1 MAJOR):** `--only-non-approving` (`code-review.md:114`; pinned at
  `tests/test_rejection_briefs.py:623-627`) today reads "Only rejections are recorded". The sidecar must
  record ALL verdicts (approvals are the missed-bug denominator). Decision: the flag keeps ONE meaning -
  "this command never authorises a plan" - and the sidecar records every verdict. Step 4 rewords line 114 and
  the pinned test so the doc and the behaviour agree.

## Implementation Steps
Ordering rule: each step carries its own test-pin updates, so `python3 -m pytest` of the touched test files is
green after EVERY step, and the argparse `--reviewer-model` (Step 2) lands before any caller passes it (Step 3).

### Step 1: Atomic tier flip (policy, generated frontmatter, literals, prose, all pins)
- **File:** `.claude/model-policy.json`, `.claude/agents/reviewer.md`, `.claude/commands/review.md`, `src/claudekit/cli/flow.py`, `.claude/agents/coordinator.md`, `scripts/gen-model-policy.py`, `tests/test_model_policy.py`, `tests/test_behavior_spec.py`, `tests/test_cli_flow.py`
- **Action:** Modify
- **Why one step:** the audit test forces `review.md`'s literal to equal the policy tier, and `test_behavior_spec`/`test_cli_flow` pin the old tier, so a policy-only step would leave the suite red.
- **Description:**
  - `model-policy.json` `roles.reviewer` (lines 146-152): `"tier": "balanced"` -> `"tier": "most-capable"`;
    delete `escalate_to` and `escalate_when` (nothing sits above most-capable; `frontier` has no roles;
    `delegation-report.py:102` already falls back via `or next(...)`). Keep `"effort": "high"`. Set
    `accountable_for` to `"Scoring a plan against the 90/100 threshold; adversarial, so most-capable (a weaker reviewer is the risky case)."`.
    Rewrite `_readme` lines 17-18 ("`reviewer` is balanced tier but reviews adversarially, so it overrides
    upward") to use `plan-implementer` (balanced, effort medium) as the role/effort-split example.
    Then run `python3 scripts/gen-model-policy.py` (writes `reviewer.md:12` `model: sonnet` -> `model: opus`).
    Never hand-edit reviewer.md.
  - `review.md:105`: `claude -p --agent reviewer --model sonnet ...` -> `--model opus` (must stay a literal
    `--model opus`: audit regex `--model\s+(opus|sonnet|haiku)`). Rewrite `review.md:8-10` ("on its
    **`balanced` tier** ... `most-capable` per `escalate_when`") to "on the **`most-capable` tier**
    (`.claude/model-policy.json`)". Do NOT touch `review.md:114` here (Step 3).
  - `flow.py:31`: `"reviewer": ("sonnet", "Read,Grep,Glob")` -> `("opus", "Read,Grep,Glob")`. Critics stay
    `"sonnet"` (:32-33). The `--model reviewer=haiku` override (main.py:3022, flow.py:213) must keep working.
    Do NOT touch the `plan-write` argument list (:227-233) here (Step 3).
  - `coordinator.md:431`: replace "Reviewer runs on its default `balanced` tier. ESCALATE reviewer to the
    most-capable tier (model override on the Agent call) when the plan is multi-phase, ... recorded as
    `escalate_when` ..." with "Reviewer runs on the `most-capable` tier (adversarial review; a weaker
    reviewer is the risky case). No escalation step: it is already at the top assignable tier."
    `coordinator.md:478`: "Coordinator/decomposition and reviewers run `balanced`" -> "Coordinator/decomposition
    runs `balanced`; the plan reviewer and architecture-heavy planners run `most-capable`; plan critics
    `balanced`; research `fast`."
  - `gen-model-policy.py:139-140` docstring: same neutral `plan-implementer` example. Docstring only.
  - Pins: `test_model_policy.py:127` `"reviewer": "sonnet"` -> `"opus"` with comment above
    `# reviewer: moved to most-capable 2026-12-09 (owner decision: a weaker reviewer is the risky case; see plan-reviewer-opus).`
    and :128 reworded to `# plan critics (2026-11-05): stay sonnet - advisory only, effort low; the reviewer moved up without them.`
    (:129 critic pins unchanged). `test_behavior_spec.py:136-137` -> `test_reviewer_earns_the_most_capable_tier`
    (`== "most-capable"`); `:144-160` -> `test_escalation_fields_live_on_roles_that_still_use_them`:
    `opensource-sanitizer` keeps `escalate_to == "most-capable"` + non-empty `escalate_when`; reviewer has no
    `escalate_to` key; `coordinator.md` contains "Reviewer runs on the `most-capable` tier" AND does NOT
    contain "Reviewer runs on its default `balanced` tier" (asserted, not eyeballed); keep the CLAUDE.md
    `- **Model routing**` anchor assertion (:158-160, still true). `test_cli_flow.py:83`:
    `--agent reviewer --model sonnet ...` -> `--model opus`; :125-127 (`reviewer=haiku`) unchanged and must pass.
- **Done when:**
  - `python3 scripts/gen-model-policy.py --check` exits 0 (no DRIFT);
  - `grep -c "Reviewer runs on its default \`balanced\` tier" .claude/agents/coordinator.md` prints `0`, and the new behavior-spec assertion for its absence passes;
  - `python3 -m pytest tests/test_model_policy.py tests/test_behavior_spec.py tests/test_cli_flow.py tests/test_context_budget_gate.py -q` is green (~45 min)

### Step 2: `--reviewer-model` argparse + record the model per verdict
- **File:** `.claude/operations/scripts/review-record.py`, `tests/test_review_rates.py`
- **Action:** Modify / Create
- **Description:**
  - `main()` (:1418-1428): `pw.add_argument("--reviewer-model", dest="reviewer_model", default=None)`. Optional,
    so every existing caller keeps working; nothing passes it yet (Step 3).
  - `ROUND_KEYS` (:78-79): append `"reviewer_model"` so a re-review keeps the model of every earlier round
    in `rounds` (`_prior_rounds`, :1249; `emit_brief` history, :528).
  - New helper `_task_model(transcript: Path) -> Optional[str]` next to `_task_review` (:648): scan the JSONL,
    return the `message.model` string of the LAST assistant line that has one; None otherwise. Stdlib only,
    py3.9-safe annotations.
  - `cmd_plan_write` (:1258): `model, model_source = args.reviewer_model or "unknown", "asserted"` (source is
    `"unknown"` when no flag). In the `--from-task` branch (:1285-1296) after `_task_review`, if
    `_task_model(transcript)` returns a value: set `model, model_source = that, "transcript"`. **Disagreement:**
    if `--reviewer-model` was ALSO given and differs from the transcript model, keep the transcript value
    (truth), store `"model_asserted": <flag value>` in the record, and print
    `NOTE: --reviewer-model <X> disagrees with transcript model <Y>; recording <Y>` to stderr (exit code
    unchanged, never blocks an approval). Add `"reviewer_model"` and `"model_source"` to the `record` dict
    (:1319-1326).
  - `emit_brief` row (:577-599): add `"reviewer_model": record.get("reviewer_model", "unknown")`.
  - Do not change `plan-check` or any gate logic: the model is attestation data, never an input to approval.
  - Tests (new `tests/test_review_rates.py`, tmp-project pattern of `test_rejection_briefs.py:55`, script via
    subprocess, `ECC_HOOK_PROFILE` forced): (a) `plan-write --from-review X --reviewer-role reviewer
    --reviewer-model opus` stores `reviewer_model: opus` + `model_source: asserted`; a second write keeps
    round 1's model in `rounds[0]`; (b) `--from-task <path.jsonl>` with a fake transcript whose last assistant
    line has `"model":"claude-opus-5"` stores `model_source: transcript`; (b2) same transcript plus
    `--reviewer-model sonnet` stores `claude-opus-5`, `model_asserted: sonnet`, stderr contains `disagrees`,
    exit 0. (The r1 "meta file role" wording is dropped: it named nothing the code reads.)
- **Done when:** `python3 -m pytest tests/test_review_rates.py tests/test_rejection_briefs.py -q` green; `review-record.py plan-write --help` lists `--reviewer-model` (~30 min)

### Step 3: Callers pass the model
- **File:** `src/claudekit/cli/flow.py`, `.claude/commands/review.md`, `tests/test_cli_flow.py`, `tests/test_review_rates.py`
- **Action:** Modify
- **Description:**
  - `flow.py:231-233`: add `"--reviewer-model", models.get("reviewer", AGENTS["reviewer"][0])` to the
    `plan-write` argument list (before the positional `plan_md`) so scripted flows record the model that ran.
  - `review.md:114`: add `--reviewer-model opus` to the scripted `plan-write` line (literal, sibling of
    :105). `review.md:44` (Task path, `--from-task`) needs no flag: the model is read from the transcript.
    Check `review.md` is within its own line budget (UNVERIFIED which test pins it; the edit adds no line).
  - `test_cli_flow.py`: after the happy-path flow read the `*.plan.json` under `.claude/reports/reviews/` and
    assert `reviewer_model == "opus"`; in the haiku-override test assert `"haiku"`.
  - `test_review_rates.py` (e): the `--model X` on `review.md`'s reviewer line equals its `--reviewer-model X`.
- **Done when:** `python3 -m pytest tests/test_cli_flow.py tests/test_review_rates.py tests/test_model_policy.py -q` green (~20 min)

### Step 4: `record-code-review` becomes real; non-authorising sidecar
- **File:** `.claude/operations/scripts/review-record.py`, `.claude/commands/code-review.md`, `.claude/knowledge/rejections/README.md`, `tests/test_rejection_briefs.py`, `tests/test_review_rates.py`
- **Action:** Modify
- **Description:**
  - Parser `record-code-review` with `--report FILE`, `--plan FILE`, `--session-id`, `--only-non-approving`
    (`store_true`; help: "declaration that this command never authorises a plan; true with or without the flag").
    `cmd_record_code_review(args)` reads the report and calls the existing `parse_verdict` (:184), which returns
    `(score:int, decision:str, findings:list[str])`: findings are strings of the exact form
    `"[CRITICAL|MAJOR|MINOR] <text truncated to 200 chars>"` (regex `_FINDING_RE`, :156), at most 40 kept
    (:204). The code-reviewer block is the same `=== REVIEW ===` grammar (code-reviewer.md:279-285; mapping table
    :268-271: APPROVE->APPROVED 95, REQUEST CHANGES->REVISE 75, BLOCK->REJECTED 60).
  - **`critical_major`** = `sum(1 for f in findings if f.startswith(("[CRITICAL]", "[MAJOR]")))`. Known limit:
    bounded by the 40-finding cap in `parse_verdict`; documented in the `rates` footer, not worked around.
  - `parse_verdict` returning `(None, None, [])` (e.g. `CANNOT REVIEW`, no block) -> print `SKIPPED: no
    parseable verdict` and exit 0 (announced, not silent). A missing `--plan` file or report file -> `Error:`
    on stderr, exit 1 (this subcommand is not a gate, so no exit 2).
  - Row appended as ONE JSON line to the sidecar `<slug>.post.jsonl` where the path is
    `_plan_record_path(plan)` (:1211) with the `.plan.json` suffix replaced by `.post.jsonl`:
    `{"source":"code-review","plan_sha256":<sha256_of(plan)>,"score":..,"decision":..,"critical_major":..,"recorded_utc":..,"session_id":..}`.
  - **Symlink refusal (exact):** the existing `_safe_write` (:227-238) refuses a symlink on the leaf and its
    three ancestors (`path, path.parent, path.parent.parent, path.parent.parent.parent` via `is_symlink()`)
    but it OVERWRITES (`write_text`), which would destroy the append-only log. Extract that loop into
    `_symlink_in_chain(path) -> Optional[Path]` (behaviour-preserving: `_safe_write` calls it and prints the
    same `Error: refusing to write through symlink: <p>`), and add `_safe_append(path, line) -> bool` that
    uses the same helper, then `mkdir(parents=True, exist_ok=True)` and `open(path, "a")`. Existing symlink
    tests of `_safe_write` must stay green (proves the extraction is behaviour-neutral).
  - **Invariant (safety):** `cmd_record_code_review` has NO code path that writes or edits
    `<slug>.plan.json`, and `plan-check` never reads the sidecar. A diff-review APPROVE therefore cannot
    authorise a plan - the exact property `--only-non-approving` protects. The sidecar records ALL verdicts.
  - **`code-review.md:114` reword IN PLACE (same single line, zero added lines):** from
    "**Only rejections are recorded**, and `--only-non-approving` enforces it: an APPROVE from a *diff* review must never approve a plan it never scored."
    to "**Every verdict is logged to a non-authorising sidecar**; `--only-non-approving` means this command never authorises a plan: an APPROVE from a *diff* review must never approve a plan it never scored."
    Heading line :112 ("Step 5c: Record a NON-APPROVING verdict") reworded in place to
    "Step 5c: Log the verdict (never authorises a plan)". Keep :121 and the literal `--only-non-approving`.
  - **Line budget (`tests/test_rejection_briefs.py:1040`, `CALLERS = {"code-review.md": 140}`; check is
    `len(text.split("\n")) - 1 <= 140`):** this tree's file is 139 lines (1 spare); `fix/code-review-gate`'s is
    138. This step must add NET ZERO lines. After the rebase onto the gate branch recount; the budget is
    absolute, so the file must still be <= 140 and not grow versus the rebased pre-edit count. If the gate
    branch raised `CALLERS`, take its value; never raise it here.
  - `rejections/README.md:66-72` ("Why /code-review records only BLOCK and REQUEST CHANGES"): rewrite, same
    length +3 lines max: `--only-non-approving` now means "never authorises a plan"; the write goes to a
    separate sidecar `*.post.jsonl` used only by `rates`; the original design (non-approving rounds written
    into the plan record) was never implemented because the subcommand did not exist (F1).
  - Tests: `test_rejection_briefs.py:623-627` renamed `test_code_review_never_authorises_a_plan`: asserts
    `"--only-non-approving" in text`, `"Only rejections are recorded" not in text`, and keeps the docstring's
    safety property. Docstring at :619-620 stays true. `test_review_rates.py` (c): `record-code-review`
    appends one row, leaves `<slug>.plan.json` byte-identical, SKIPs a `CANNOT REVIEW` report with exit 0;
    (c2) an APPROVED report WITH and WITHOUT `--only-non-approving` both append a row (decision `APPROVED`),
    proving all verdicts are recorded and the flag does not change recording; (c3) a symlinked
    `.claude/reports` makes the command exit non-zero and write nothing outside the tree; (f) `plan-check`
    verdict is unchanged by a sidecar containing a REJECTED row.
- **Done when:**
  - `review-record.py record-code-review --report r.txt --plan p.md` exits 0, appends one row, plan record bytes unchanged;
  - `wc -l .claude/commands/code-review.md` <= 140 AND not greater than its pre-edit count (net 0 lines);
  - `python3 -m pytest tests/test_rejection_briefs.py tests/test_review_rates.py -q` green, including `TestTheCallSitesPassItExplicitly` (~45 min)

### Step 5: `rates` report (kickback and missed-bug by model)
- **File:** `.claude/operations/scripts/review-record.py`, `tests/test_review_rates.py`
- **Action:** Modify
- **Description:** subcommand `rates [--since YYYY-MM-DD] [--last N]` (default all). New code in small
  functions (each <=50 lines, complexity <=10): `_load_records(dir)`, `_model_bucket(raw)`, `_rates(records, posts)`,
  `cmd_rates(args)`. No new script file, so no component-count or install-manifest change.
  - **Valid decisions:** `VALID_DECISIONS = ("APPROVED", "CONDITIONAL", "REVISE", "REJECTED")` (:70). A plan
    round "kicked back" = decision in (`CONDITIONAL`, `REVISE`, `REJECTED`); "approved" = `APPROVED`.
  - **Records:** every `*.json` in `.claude/reports/reviews/` excluding `*.ops.json`, with keys `decision` and
    `plan_sha256` or `score` (old `<slug>.json` names exist, e.g. `bash-payload-gate.json`). A record whose
    decision is missing or not in `VALID_DECISIONS` is NOT counted in any numerator or denominator; it is
    counted once in a footer line `skipped (unreadable decision): N`. Unparseable JSON is skipped the same way.
  - **Bucket:** `reviewer_model` containing `opus`/`sonnet`/`haiku` -> that family; key absent -> `legacy`
    (pre-change, Sonnet by policy then); other string -> `other`; `"unknown"` -> `unknown`.
  - **Kickback rate** per bucket = plans whose FIRST round (`rounds[0]` if present else the record itself) has
    a kicked-back decision / plans. Bucket = model of that first round. Also mean rounds per plan.
  - **Missed-bug rate** per bucket = among plans whose LATEST record is `APPROVED` and that have >=1 valid
    sidecar row, the share with any row where `critical_major >= 1` OR `decision` in (`REVISE`, `REJECTED`).
    Bucket = model of the approving (latest) round. A sidecar row is VALID only if `decision` is in
    `VALID_DECISIONS` and `critical_major` is an `int` >= 0; an invalid row is ignored and counted in the
    `skipped` footer. A `CONDITIONAL`/`APPROVED` row with `critical_major == 0` is not a miss. Rows whose
    `plan_sha256` differs from the approved record's are counted but flagged `(plan changed after approval)`
    and excluded from the rate.
  - **Output (plain text, exit 0 always; no data prints `no records`):** header line
    `indicative, not comparable: code review is user-triggered (selection bias) and counts any finding, related to the plan or not`;
    table `bucket | plans | kicked-back | rate | approved+reviewed | missed | rate`, denominators beside every
    rate (`1/2`); a bucket with 0 denominator prints `-`. Until BOTH the `opus` and `legacy` buckets have >=20
    plans, the `indicative, not comparable` label stays and a line `n<20 in: <buckets>` names the short ones.
    Footer lists `skipped`, flagged rows, and the 40-finding cap on `critical_major`.
  - Tests (`test_review_rates.py`, (d) with exact numbers): synthetic store of 4 plans - legacy-A (round 1
    REVISE, round 2 APPROVED, no model key), legacy-B (APPROVED, no model key), opus-C (APPROVED round 1,
    `reviewer_model: opus`), opus-D (APPROVED round 1, opus) - plus: sidecar C = one row APPROVED
    `critical_major 0`, plus one row with a different `plan_sha256` and decision REJECTED; sidecar D = one row
    REVISE `critical_major 2`; one `x.ops.json` and one record with `decision: "WEIRD"`. Expected: legacy
    plans 2, kicked-back 1/2 = 50.0%, mean rounds 1.5, missed `-`; opus plans 2, kicked-back 0/2 = 0.0%, mean
    rounds 1.0, approved+reviewed 2, missed 1/2 = 50.0%; footer `skipped (unreadable decision): 1`, one
    `(plan changed after approval)` flag; the `ops.json` is absent from every count; both buckets show
    `indicative, not comparable` (n<20). Also: `rates` on an empty store prints `no records`, exit 0; a sidecar
    row with `decision: "MAYBE"` is skipped, not counted.
- **Done when:** `python3 -m pytest tests/test_review_rates.py -q` green; running `rates` in this repo prints a `legacy` row from the ~17 existing records and no `opus` row until new reviews run (~40 min)

### Step 6: Changelogs and session state
- **File:** `CHANGELOG.md`, `.ai/CHANGELOG_AI.md`, `.ai/SESSION_STATE.md`
- **Action:** Modify
- **Description:** `[Unreleased]` entry in CHANGELOG.md: reviewer moves to most-capable (Opus); `rates` report;
  `record-code-review` implemented (was a dangling call); `--only-non-approving` now means "never authorises a
  plan". `.ai/CHANGELOG_AI.md`: maintainer note with the rationale, the critics-stay-Sonnet decision, the
  revert criterion (Risk Assessment) and how to read `rates`. `.ai/SESSION_STATE.md` (CLAUDE.md requires it
  before ending a work period): record the branch, the rebase-on-gate note, and the `rates` re-check date.
- **Done when:** entries present in all three files; `python3 scripts/gen-docs.py --check` still exits 0 (~10 min)

## Testing Strategy
Behavioural, via subprocess against tmp trees (Steps 2-5). Regression for F1 (the dangling subcommand) is
tests (c)/(c2)/(c3). The audit test `EveryHandWrittenModelNameIsAccountedFor` is the guard that review.md's
literal matches the policy. After EVERY step the touched test files are green (see each Done-when). Full
suite once at the end: `python3 -m pytest tests/ -q`.

## Validation commands
```
python3 scripts/gen-model-policy.py --check
python3 -m pytest tests/ -q
ruff check src/ tests/ scripts/ .claude/operations/scripts/
mypy
python3 scripts/gen-docs.py --check
python3 scripts/gen-registry.py --check
python3 scripts/check-context-floor.py --check
python3 .claude/operations/scripts/review-record.py rates
wc -l .claude/commands/code-review.md   # <= 140
```
Baseline: `gen-model-policy.py --check` = "Model policy in sync: 24 agent roles." rc=0 (main session,
2026-12-09); expect the same before and after Step 1.

## Rollback Plan
`/rollback` to the `ck-checkpoint/<epoch>` tag taken before the first edit. Targeted undo of just the tier:
revert `.claude/model-policy.json` reviewer block, re-run `python3 scripts/gen-model-policy.py`, revert the
`--model` literal in `review.md:105` and `flow.py:31`, and the test pins. Measurement additions are additive:
sidecar `*.post.jsonl` files and the extra record keys are ignored by `plan-check`/`plan-gate`, so they can
stay on rollback.

## Alternatives considered
- **Escalate to Opus only for multi-phase plans (the old `escalate_when` rule):** rejected. It was already the
  policy and it relied on the coordinator remembering to override; the owner's concern is the risky case being
  silently weak, and a per-plan judgement call is exactly where it is skipped. Always-Opus is one line of
  policy and is measurable with `rates`; the revert criterion bounds the cost of being wrong.
- **Keep Sonnet but raise effort (medium -> high / more turns):** rejected for v1. Effort is already `high`
  for the reviewer; the gap the owner cites is capability on adversarial reasoning, which more effort on the
  same model does not close. Could be tried if the revert criterion fires.
- **Cross-model second reviewer (e.g. a Sonnet + Opus pair, or a non-Anthropic model):** rejected. Research
  basis (arXiv 2410.21819, 2610.01471, 2607.21656): fresh-context same-tier review is about as good as
  cross-model, and a second reviewer doubles spend and adds a tie-break rule the gate (`plan-check`, one
  verdict per plan) does not have.
- **Opus for the plan critics too:** rejected (Scope): advisory only, no gate authority, run every `/review`.

## Risk Assessment
- **Low:** policy/frontmatter flip (generator-owned, audit-tested); prose edits; additive record keys.
- **Medium - cost:** most-capable is priced at 4/20 USD per Mtok input/output vs balanced 2/10
  (`model-policy.json:38,45`), i.e. about 2x per `/review` token for the reviewer role. `maxTurns: 30` and the
  hook-enforced token/turn caps are unchanged, so worst-case spend is bounded at roughly double the old
  worst case. Critics stay Sonnet, so the per-`/review` increase is the reviewer's share only. Prices belong
  to `delegation-report.py`; compare there.
- **Medium - `record-code-review`:** changes a documented command that has been failing silently;
  `/code-review` runs gain a new sidecar write (append-only, symlink-refusing, never touches plan records).
  `_symlink_in_chain` extraction touches `_safe_write`, a function shared by the gate-adjacent write path:
  mitigated by keeping its message and behaviour identical and by the existing symlink tests staying green.
- **Medium - metric validity and selection bias:** `/code-review` is user-triggered, so the missed-bug
  denominator is "plans somebody chose to code-review", not all approved plans, and the choice may correlate
  with plan size or doubt. v1 also counts ANY critical/major finding, including bugs unrelated to the plan,
  which inflates the rate. Therefore `rates` labels its output `indicative, not comparable` until `opus` AND
  `legacy` each have n>=20, and this plan never claims a causal result before then. Kickback is confounded by
  plan quality over time and by strictness (a stricter Opus raises kickback AND may lower missed bugs); read
  the two numbers together. The legacy bucket is inferred (no model recorded), not measured.
- **Revert criterion:** after both buckets reach n>=20 (check at the next `rates` run past that point), if the
  `opus` missed-bug rate is NOT lower than the `legacy` rate AND the `opus` kickback rate is not higher
  (Opus is neither catching more at the gate nor leaving fewer bugs behind), propose reverting the tier to
  `balanced` (revert steps above) to the owner. The decision stays the owner's; the report only supplies the
  numbers. If the transcript model and `--reviewer-model` ever disagree the NOTE in Step 2 surfaces it.
- **High:** none. No gate logic (`plan-check`, `plan-gate`, thresholds) changes.
- GOD-NODE: UNVERIFIED (project-graph not consulted). `review-record.py` is imported by `plan-gate` paths and
  `flow.py` via subprocess; the new `--reviewer-model` flag is optional so older callers keep working.
- Merge-order risk: `code-review.md` is also edited by `fix/code-review-gate` (Step 2b, a different region
  from :112-116). Merge the gate branch first, rebase this one, recount lines (Step 4 done-when).
- Prior-rejection match: still not searchable by the planner (see Phase 0; implementer runs both searches). A
  past change "reviewer opus -> sonnet for token economy" exists (CHANGELOG.md:3436); this plan differs by
  keeping hook-enforced turn/token caps and adding a measurement plus an explicit revert criterion.

## Code Quality
- `_task_model` - single responsibility: extract the model id from one subagent transcript.
- `cmd_record_code_review` - single responsibility: append one non-authorising post-implement row;
  `_symlink_in_chain` / `_safe_append` - one job each, shared by both writers.
- `_load_records` / `_model_bucket` / `_rates` / `cmd_rates` - load, classify, compute, print; each separate.
- New cases are added by: a new `source` value in the sidecar row (verifier later) and a new bucket family in
  `_model_bucket`'s lookup tuple, not new branches in `_rates`.
- Limits: no new function over 50 lines, complexity 10, 5 params, nesting 4.
- Over-limit functions touched: `cmd_plan_write` (:1258-1341, already ~84 lines) gains ~10 lines (model +
  disagreement note); justified as the single write site of the record; extracting it is out of scope
  (pre-existing, grandfathered).

## Revision r2 log (reviewer r1: REVISE 86)
- MAJOR `--only-non-approving` vs sidecar -> F4 + Step 4: flag = "never authorises a plan", sidecar records all, line 114 reworded in place, tests (c2) and the renamed pin test.
- MINOR line budget -> Step 4 line-budget bullet + done-when `wc -l` <= 140, net 0, rebase-on-gate note.
- MINOR SESSION_STATE.md -> in `Files:` and Step 6. `tests/test_rejection_briefs.py` also added (the pinned test is edited).
- MINOR hard pre-gates -> "Agreed rules checked" records both results (2026-12-09); implementer re-runs them.
- MINOR stale step map / Status -> rewritten.
- MINOR metric caveat -> Step 5 output header + Risk Assessment.
- Critic items: ordering (Steps 1-3), finding format / `critical_major` / symlink check (Step 4), valid decisions + numeric test (Step 5), absence assertion (Step 1), alternatives/cost/selection bias/revert criterion/disagreement log (Alternatives, Risk, Step 2).

HANDOFF TO: reviewer
Plan: .claude/plans/plan-reviewer-opus.md | Tier 3 | Files: 17
Focus: (1) F4 flag semantics and the in-place line-114 reword vs the 140-line budget; (2) step ordering keeps every touched test file green after each step; (3) `_symlink_in_chain` extraction is behaviour-neutral for `_safe_write`; (4) Step 5 numeric expectations match the stated rules.
