# Plan: ChaosEngine round 2 docs (package Q10: B8, B11, B12, BACKLOG drift)

Status: approved (reviewer 91/100, round 1; minors 1 and 4 applied)
Tier: 2 (skill prose, one maintainer doc, a changelog fragment; no `src/`, no hook, no settings, no test edit)
Files: .claude/plans/plan-ce-hook-latency.md, .claude/skills/git-workflow/SKILL.md, .agents/skills/git-workflow/SKILL.md, .claude/skills/finishing-a-development-branch/SKILL.md, .agents/skills/finishing-a-development-branch/SKILL.md, .claude/skills/verification-before-completion/references/gate-and-traps.md, .ai/BACKLOG.md, changelog.d/ce-docs-round2.md

Next step: Step 1.

## Overview

Docs package that closes round 2 of the ChaosEngine gaps (progress table row Q10):
- B12: a "push, watch CI, fix red, rerun a suspected flake once" loop in git-workflow and
  finishing-a-development-branch.
- B11: four pre-done checklist items from obra/superpowers that our verification skill lacks.
- B8: prove (no edit) that `tests/test_skill_references.py` goes red on a dead reference link.
- `.ai/BACKLOG.md` drift on the two P0.7 items (lines 34-41).

Out of scope: the `plan-ce-*` Status lines (they wait for #153-#157 to merge), any code.

## Phase 0: evidence (worktree cut from origin/main fbc17643)

- `gh` flags, all confirmed by local `--help` (gh on the Pro), not only by the web report:
  `gh pr checks --watch` ("Watch checks until they finish"), `--fail-fast` ("Exit watch mode on first
  check failure"), `gh run view --log-failed` ("View the log for any failed steps in a run or specific
  job"), `gh run rerun --failed` ("Rerun only failed jobs, including dependencies"),
  `gh run watch --exit-status`. Manual pages: https://cli.github.com/manual/gh_pr_checks,
  https://cli.github.com/manual/gh_run_rerun, https://cli.github.com/manual/gh_run_watch.
- Flake rule: no official GitHub flake-triage guidance exists (research found none). "Rerun once; same
  commit red twice = real" is written as TOOLKIT POLICY, not as GitHub guidance. Supporting practice
  (secondary): a test is flaky when a retry on the same commit passes
  (https://arxiv.org/html/2602.02307v1).
- B11 source: https://raw.githubusercontent.com/obra/superpowers/main/skills/verification-before-completion/SKILL.md.
  Grep of our skill + `references/` for `agent`, `red-green|fail first`, `original symptom|reproduc`
  found nothing; `re-read|plan` hits only gate-and-traps.md generically. Missing items:
  1. An agent's or subagent's success report is a claim: check the VCS diff and rerun the proof.
  2. A bug fix is verified by rerunning the original symptom, not only the new test.
  3. A regression test is proven by red-green: it fails with the fix reverted, passes with it.
  4. Re-read the plan/request and tick each requirement against evidence before claiming done.
- Budget: `ck skill audit` limits are 300 lines / 2000 tokens (`src/claudekit/skill_fit.py:72-73`).
  verification-before-completion body is 152 lines / 1486 tokens and is in `WAVE_1`
  (`tests/test_skill_references.py:29-36`), so B11 goes into `references/gate-and-traps.md`
  (already linked), not the body. git-workflow 274/1454 and finishing 263/1263: each gains at most
  ~16 lines, staying under 300.
- Mirror: `.agents/skills/{git-workflow,finishing-a-development-branch}/SKILL.md` differ from the live
  copy only by `disable-model-invocation: true` in frontmatter, so the same body edit is applied to
  both (no `.claude/` path or "Claude" word in the new text, so no Codex substitution needed).
  `.agents/skills/verification-before-completion/` is an older adapted copy with no `references/`;
  it is not touched (`scripts/gen-agents-mirror.py:1-8`: content drift is a judgement call).
- BACKLOG: `.ai/BACKLOG.md:34-37` (mechanical DoD at Stop) is only partly delivered: PR #154 ships an
  UNWIRED stop gate that checks verification-after-edit only (not review, delivery, learning loop)
  and is unmerged. `.ai/BACKLOG.md:38-41` (failure-fingerprint breaker) is already done by
  `reflection-gate.py:382-399` + `reflection.py record_receipt` (progress table row Q3, owner note
  "close B2 as DONE").

## Agreed rules checked

G-001/G-004 (no main merge; PR only), G-008 (skill writes: plan + review; owner approved planning Q10
2026-12-14), G-040 (no code; n/a). No conflict.

## Steps

1. git-workflow: after the `### Creating a Pull Request` block (`.claude/skills/git-workflow/SKILL.md:164-177`)
   add `### Watching CI After a Push` (both copies):
   ```bash
   gh pr checks --watch --fail-fast      # wait; stop at the first red
   gh run view <run-id> --log-failed     # read only the failed steps
   gh run rerun <run-id> --failed        # ONLY for a suspected flake, once
   ```
   Then 4 rules: a red you can explain from the diff is fixed, not rerun; a red unrelated to the diff
   gets ONE `--failed` rerun on the same commit; red again on the same commit = real, fix or report it;
   record each rerun (run id + reason) in the PR or report. Label: "toolkit policy; GitHub publishes
   no flake-triage rule".
2. finishing-a-development-branch: in `### Option B: Create Pull Request` "What happens" (lines 97-100)
   add step "3. Watch CI to green (git-workflow: Watching CI After a Push); a PR with red or pending
   checks is not finished", renumber the old step 3. Both copies.
3. gate-and-traps.md: append `## Checklist additions (superpowers)` with items 1-4 from Phase 0, each
   one line plus the source URL once.
4. BACKLOG: line 34 item stays `[ ]`, append "Partial: PR #154 (unmerged, unwired) checks
   verification-after-edit only; review/delivery/learning-loop parts remain." Line 38 item -> `[x]`
   with "Done: .claude/hooks/reflection.py:964-977 (pending_checkpoint: different fingerprints -> task,
   same -> deep), enforced by reflection-gate.py:382-399 (ChaosEngine round 2, Q3)." Source of the
   owner note: claudekit/.claude/plans/progress-chaosengine.md:52 (outside this worktree).
5. `changelog.d/ce-docs-round2.md`: `### Docs` bullet for the CI-watch loop and checklist items.
   Then `python3 scripts/gen-docs.py` (regenerates INDEX/counts if needed).
6. B8 proof (no commit): copy the repo tree to the scratchpad, rename one link target in a scratch
   `references/*.md` link inside a WAVE_1 SKILL.md, run `pytest tests/test_skill_references.py -q`
   there, expect red naming the dead link; record the output in the PR body. Original tree untouched.

## Validation commands

```bash
python3 -m pytest tests/test_skill_references.py tests/test_new_skills.py tests/test_structure.py -q
PYTHONPATH=src python3 -m claudekit.cli.main skill audit --json   # 3 skills not over_budget
python3 scripts/gen-agents-mirror.py --check
python3 scripts/gen-docs.py --check
python3 scripts/gen-plan-index.py --check
for d in .claude .agents; do grep -c "Watching CI After a Push" $d/skills/git-workflow/SKILL.md; done   # 1 each
for s in git-workflow finishing-a-development-branch; do diff <(sed '1,/^---$/d;1,/^---$/d' .claude/skills/$s/SKILL.md) <(sed '1,/^---$/d;1,/^---$/d' .agents/skills/$s/SKILL.md); done  # empty
```

## Done when

All validation commands pass; B8 red output recorded; PR opened from `ce/docs-round2`; progress row
Q10 updated.

## Rollback

Revert the single commit; docs only.

## Risks

- Policy text read as GitHub guidance: mitigated by the explicit label in Step 1.
- Mirror drift: Step 1-2 edit both copies; `gen-agents-mirror.py --check` covers membership only, so
  a `diff` of the two bodies (frontmatter excluded) is part of the self-check.
