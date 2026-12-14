---
description: "Review actual code — files, directories, or a GitHub PR — for bugs, security issues, and quality problems"
argument-hint: "[<path>|--pr <N>] [--severity critical|high|all] [--skip-gate]"
model: opus
---

# Code Review Command

Invokes the `code-reviewer` agent to review actual code diffs, files, or pull requests. Produces a ranked findings report with specific file:line references and actionable fix suggestions.

Distinct from `/review` which validates implementation plans. This command reviews working code.

## Mandatory Skills

- **using-superpowers** - Core capabilities
- **security-checklist** - OWASP Top 10 review
- **differential-security-review** - Detect removed security controls

## Task

Review: $ARGUMENTS

---

## Execution Steps

### Step 1: Parse Target

```bash
ARGS="$ARGUMENTS"
SEVERITY="all"
TARGET=""
PR_NUM=""

# Extract severity filter
echo "$ARGS" | grep -q '\-\-severity' && \
    SEVERITY=$(echo "$ARGS" | grep -oE '\-\-severity[[:space:]]+[^[:space:]]+' | awk '{print $2}')

# Extract PR number
if echo "$ARGS" | grep -q '\-\-pr'; then
    PR_NUM=$(echo "$ARGS" | grep -oE '\-\-pr[[:space:]]+[0-9]+' | grep -oE '[0-9]+')
    echo "Reviewing PR #$PR_NUM"
else
    TARGET=$(echo "$ARGS" | sed -E 's/--severity[[:space:]]+[^[:space:]]+//; s/(^|[[:space:]])--skip-gate([[:space:]]|$)/ /g' | xargs)
    [ -z "$TARGET" ] && TARGET="."
    echo "Reviewing: $TARGET"
fi
```

### Step 2: Gather the Artifact

**For a file or directory:**
```bash
[ -n "$TARGET" ] && find "$TARGET" \( -name "*.ts" -o -name "*.tsx" -o -name "*.py" -o -name "*.go" -o -name "*.rs" -o -name "*.js" \) 2>/dev/null | grep -v -e node_modules -e .git | head -30
```

**For a PR:**
```bash
if [ -n "$PR_NUM" ]; then
    gh pr view "$PR_NUM" --json title,body,files,commits
    gh pr diff "$PR_NUM"
fi
```

### Step 2b: Gate (build, lint, tests) - runs BEFORE any reviewer

```bash
ARGS="${ARGS:-$ARGUMENTS}"; GATE_OUT=.claude/reports/last-review-gate.txt; mkdir -p "${GATE_OUT%/*}"
if echo "$ARGS" | grep -qE -- '(^|[[:space:]])--skip-gate([[:space:]]|$)'; then echo "GATE SKIPPED (--skip-gate): build/lint/tests NOT run"
elif bash .claude/hooks/post-implement.sh >"$GATE_OUT" 2>&1; then echo "GATE PASS"; grep Skipping "$GATE_OUT"; tail -8 "$GATE_OUT"
else echo "GATE RED"; tail -60 "$GATE_OUT"; exit 1; fi
```

On GATE RED print `CODE REVIEW STOPPED - GATE RED` with that tail, then STOP: do not run Steps 3-5c, do not spawn `code-reviewer`, do not touch `last-code-review.txt`. Fix the build and rerun.
Spawn the reviewer only if the output has the literal token `GATE PASS` or `GATE SKIPPED`; otherwise STOP.
Set `Gate: skipped` for GATE SKIPPED, `Gate: unconfigured` if the output has `Skipping` lines, else `Gate: pass`.
**Step 2c (advisory risk budget):** `RANGE="${RANGE:-HEAD~1..HEAD}"; python3 .claude/operations/scripts/review-risk.py classify --range "$RANGE"` (on failure: one generalist round); print its `RISK:`/`BUDGET:`/`NOTE:` lines in the report; per round use `review-risk.py lens --range "$RANGE" --round N` and `prompt --lens <name> --range "$RANGE"`. Rules: `reviewer-reference.md` `## Review lenses`.

### Step 3: Route to code-reviewer Agent

Hand off to the `code-reviewer` (Opus) agent with:
- `Gate: pass|skipped|unconfigured` (from Step 2b)
- Full file contents (not just diff lines — context matters)
- Severity filter: critical-only, high+, or all
- Domain context: auth/payments/api/infra (derived from file paths)

The code-reviewer applies its dimensions in priority order (see `code-reviewer.md`).

### Step 4: Apply Severity Filter

`--severity critical` shows Critical only; `high` shows Critical + High; `all` (default) shows everything.

### Step 5: Present Report

```
CODE REVIEW REPORT — Target: <files/PR> | Severity: <all|high|critical> | Gate: <pass|skipped|unconfigured> | Files: N
VERDICT: [APPROVE | APPROVE WITH SUGGESTIONS | REQUEST CHANGES | BLOCK]
Summary: Critical: N | High: N | Medium: N | Low: N
CRITICAL / HIGH / MEDIUM / LOW, most severe first:
  [C1] <finding>  File: <path:line>  Fix: <specific fix>
Positive observations: <what the change got right>
```

### Step 5b: Save the report VERBATIM (Step 5c reads this file)

```bash
REVIEW_OUT="${REVIEW_OUT:-.claude/reports/last-code-review.txt}"
mkdir -p "$(dirname "$REVIEW_OUT")"
cat > "$REVIEW_OUT" <<'CODE_REVIEW_REPORT'
REPLACE THIS LINE WITH THE REPORT ABOVE, VERBATIM, INCLUDING ITS VERDICT BLOCK
CODE_REVIEW_REPORT
```
### Step 5c: Log the verdict (never authorises a plan)

**Every verdict is logged to a non-authorising sidecar**; `--only-non-approving` means this command never authorises a plan: an APPROVE from a *diff* review must never approve a plan it never scored.
This step derives no verdict of its own — one parser owns that. `REVIEW_OUT` is Step 5b's file; `PLAN_FILE` is the plan that produced the code (newest plan by default, as in `/review`). Skip it for a `CANNOT REVIEW` round; skips are announced, never silent.
Contract: `.claude/knowledge/rejections/README.md`.

```bash
REVIEW_OUT="${REVIEW_OUT:-.claude/reports/last-code-review.txt}"
PLAN_FILE="${PLAN_FILE:-$(ls -t .claude/plans/plan-*.md 2>/dev/null | head -1)}"
python3 .claude/operations/scripts/review-record.py record-code-review \
  --report "$REVIEW_OUT" --plan "$PLAN_FILE" --session-id "${CLAUDE_SESSION_ID:-}"
```

---

## Usage Examples

- `/code-review src/auth/` — review all files in the auth module
- `/code-review --pr 42` — review GitHub PR #42
- `/code-review src/api/payments.ts --severity high` — high+ findings only
- `/code-review src/ --skip-gate` — skip the build/lint/tests gate (announced)

## Notes

- Does NOT modify any code — read-only analysis only
- Findings are confidence-filtered: only real issues with file:line references
- NEVER reports style nitpicks without functional or security impact
