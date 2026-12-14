# Plan: known-red classifier (audit-chaosengine-2026-12-14 row B4, package Q7)

Status: SKIP recommended
Tier: 1 (this plan writes only itself; no source is changed)
Files: .claude/plans/plan-ce-known-red.md

## Overview

Audit row B4: "a test already red on origin/main is not blamed on the PR", reference
`ce-src/scripts/ci/known_red.py`, rated Medium, "add only if ck CI gets flaky/red-trunk episodes".
Verdict: do not build now. Revisit only on the trigger below.

## Phase 0 evidence (origin/main, worktree claudekit-ce-known-red)

1. The reference is a reader, not a detector. `known_red.py:28-42` only looks a test name up in
   `.chaos-engine-state/known-red.json` under the key `origin/main`. It runs no pytest and makes
   no worktree. Something else has to write that file. Claudekit has no producer of it, so a port
   would be an empty lookup until a second component (a main-branch red recorder) is also built.
2. The existing P8 classifier (`.claude/operations/scripts/failure-classify.py:141-160`) classifies
   one failure's text into product / non_product / unknown. Its input is output text plus an exit
   status (`classify(text, status)`, line 141). It has no notion of a test id, a base ref or
   persisted state, and its header (lines 18) says "no state". A known-red verdict would be a new
   class that needs a test id and a base-run record. That is a different contract, not an extension.
3. No red-trunk episode is recorded for claudekit itself. Searches of `.ai/` for red trunk/main
   found one unrelated hit (`.ai/SESSION_STATE.md:1020`, a gate's push-shape fallback, fixed).
   The only "known red test" mentions are historical and were fixed by tasks 011/012
   (`review/tasks/011-ci-hardening.md:29`, `012-test-suite-behavioral-upgrade.md:42`), and CLAUDE.md
   states "zero failures tolerated". Trunk is held green by policy, so the trigger in the audit
   ("only if red-trunk episodes") has not fired. Limit: I had no git history or CI run log in this
   worktree, so "none recorded" means none in the repo's docs, not none ever. UNVERIFIED: GitHub
   Actions history for `ci.yml` push runs on main.
4. CI already runs on push to main (`.github/workflows/ci.yml:3-7`), so a red main would be visible
   in Actions. A PR-vs-main compare would be buildable then, but the consumer is the person reading
   the PR check, and the repo's rule is to fix a red main, not to carry it.
5. Misattribution risk of building it: a known-red list that is hand- or script-maintained can mask
   a PR that makes a listed test fail in a new way. CE accepts this by matching on test id only.
   That conflicts with this repo's "zero failures tolerated" rule and its mutation/red-case culture.

## Steps

1. Write this plan only. No code, no hook, no registry row, no changelog fragment, no gen-docs run.
   Nothing here touches `dispatch-registry.json`, `tests/gate_red_cases.py`, UNWIRED,
   `lint-baseline.json`, README/HOOKS counts or INDEX.md, so it has no merge-order impact.
2. Record a one-line deferral in the progress table (owner/coordinator action, outside this
   worktree): B4 = SKIP, trigger = two main-branch CI reds within 30 days from an already-red test.

## If the trigger fires (sketch, not an approved design)

Build in this order, each as its own small file under the 300-line cap:
- A recorder that, on a main push with a red pytest run, writes the failing test ids and the base
  sha to a state file (a CI step; hooks cannot see CI). Without this nothing downstream works.
- `.claude/operations/scripts/known-red.py`: `classify(root, test_id, base_sha)` returns `known-red`
  only when the record exists AND its sha equals the PR's merge-base. A stale sha means unclassified.
  This improves on CE, which has no sha check.
- Wire as an advisory second pass beside `failure-classify.py`; never blocking, fail open.
- Red-case test (must fail against a naive port): record test `t` red at sha A, then classify with
  merge-base B != A and assert `unclassified`; classify a PR failure whose id is a suffix-collision
  (`tests/a.py::test_x` vs `tests/b.py::test_x`) and assert `unclassified`. CE's suffix match
  (`known_red.py:22-25`) would call the second one known-red, so this test shows the check can fail.

## Done when

- This file exists with Status, Tier, an inline `Files:` line, Phase 0 evidence and risks.
- Coordinator records B4 as deferred with the trigger above.

## Risks

- A red main could appear and make this a real gap. Mitigation: the trigger above, and the fix-trunk
  rule already in CLAUDE.md. Cost of waiting is low because fixing trunk is the expected path.
- Owner decision needed: none to skip. If the owner wants it built anyway, the recorder is the
  larger piece and needs a CI workflow edit (`ci.yml`), which should be confirmed as in scope.
- UNVERIFIED: GitHub Actions run history on main; I could not see it from here.
