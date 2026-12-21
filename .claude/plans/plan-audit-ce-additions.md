# Plan: test audit of the ChaosEngine additions (#101-#170)

Tier: 2 (read-only audit; no source, test or config edit in this pass).
Files: .claude/plans/plan-audit-ce-additions.md, .claude/plans/audit-ce-additions-2026-12-15.md (findings, new, untracked in this worktree), /Users/omarmokhtar/IdeaProjects/claudekit/.claude/plans/audit-ce-additions-2026-12-15.md (untracked copy, step 4), /Users/omarmokhtar/IdeaProjects/claudekit/.claude/plans/plan-audit-ce-additions.md (untracked copy, step 4)

## Overview
The owner wants everything added in the ChaosEngine port tested for bugs, gaps and enhancements. Scope is all PRs merged 2026-12-12..15 (#101-#170) at origin/main 510331b2, audited in the detached worktree `claudekit-audit-ce` (`git -C <worktree> rev-parse HEAD` = 510331b24553421bb915cc9308d95b978393bfbc). The suite is already green on this tree (13594 passed), so the audit targets what tests do not exercise. It does not redo `audit-chaosengine-2026-12-13/14.md`, which are CE porting-gap audits; this one hunts defects in what landed. Fixing is out of scope. Each fix becomes its own Tier 3 plan that the owner picks.

## Agreed rules checked
- G-027/G-028: run as a session goal with this plan reviewed.
- G-035: no agent runs the full suite; targeted test files only.
- G-036: independent areas run in parallel. It names implementer worktrees; here read-only testers each get their own scratch copy instead.
- G-003: no file deletions in any repo.
- G-001: nothing is pushed.
- Evidence: `ck decide match --text "test audit of ChaosEngine additions: parallel read-only tester agents, install.sh into temp projects, targeted pytest, mutation copies, findings file"` (run 2026-12-15 at 510331b2) returned G-034, G-036, G-011. G-034 (games) and G-011 (hermes-next) do not apply to claudekit. G-041, G-019 and G-016 were seen in injected context and do not apply (no Allure, no owner ask, nothing is built).

## Areas (one tester agent each, run in parallel)
- **A. Hooks: Stop, PostToolUse, profiles.**
  - dod-stop-gate (#154, #162, #167, #168).
  - read-dedupe and advisory timeouts (#153, #164, #166).
  - memory-budget (#111, #113, #118 memory part).
  - hook wiring and fail-closed inventory (#106, #114).
  - GUARDED_HOOKS and profile declarations (#168, #169).
  - dispatch latency gate (#152).
- **B. PreToolUse blocking and security.**
  - retry-receipt-gate (#137, #150).
  - command_validator split, perf and CE fixtures (#146, #148, #155).
  - linear dangerous-pattern rows (#128).
  - remote-credential refusal (#141).
  - entropy secret scan (#157).
  - git state guards (#109, #118 git part, #126 split).
  - gate-proven-red (#140).
- **C. Ops scripts.**
  - atomic_io (#107).
  - task-checkpoint and resumable tasks (#149).
  - handoff receipt (#138).
  - tri-state outcome, flake triage, quarantine, failure-classify (#102, #108, #117).
  - project map (#103).
  - review-risk (#147).
  - instruction-conflict scan (#139).
  - fleet-sync split (#124).
- **D. Install, doctor, CLI, eval, release plumbing.**
  - install.sh lock, sweep, takeover, signals (#110, #119, #131). Area D reports behaviour only; the `tests/test_install_signals.py` 30 s timeout lead is timed by the main session alone (Consolidation 1).
  - `ck doctor --json` and doctor ids (#110, #119).
  - eval prereg, `--k` forwarding, run-evals split (#105, #125, #132, #135, #145).
  - adapt package split (#127).
  - changelog fragments (#144).
  - plan index (#143).
  - src-without-test pre-push check (#156).
  - test-depth tiers (#101).
- **E. CI, test hygiene, docs claims.**
  - Workflows and CI gates (#104, #112, #115, #120, #122, #130, #134, #142, #151, #159).
  - Test hygiene (#116, #121, #129, #133, #161, #163); includes the lead that a stale empty `index.lock` appeared in a worktree during a full-suite run (some test may run git against the live checkout and not `tmp_path`).
  - Docs and skills claims vs code (#158, #160, #165).
- **Not assigned (go straight to "not tested"):** #123 (closed, not merged), #136 and #170 (docs-only plans and session notes).

## Scratch layout and isolation (every tester)
- Scratch root `<root>` = `/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/<area>/` (area = A..E). Kept until consolidation is done. Report: `<root>/audit-<area>.md`.
- Code copy: `mkdir -p <root>/src && git -C /Users/omarmokhtar/IdeaProjects/claudekit-audit-ce archive 510331b2 | tar -x -C <root>/src`, then inside `<root>/src` only: `git init -q && git add -A && git -c user.email=a@b -c user.name=audit commit -qm base`. The copy has its own `.git`, so no git command in it can reach the worktree's gitdir. `cp -R` is NOT used: it copies the worktree's `.git` pointer file.
- All tests run from `<root>/src` as `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest <files> -q -p no:cacheprovider`. Install runs use `HOME=<root>/home` and a temp project `<root>/proj-<profile>`.
- Git commands are allowed only inside `<root>` (the copy and temp projects). Never against the worktree or `/Users/omarmokhtar/IdeaProjects/claudekit`.

## Method (every area, in order of yield)
1. **Fresh-install wiring.**
   - `install.sh` from `<root>/src` into a temp project per profile: minimal, standard, python, strict.
   - For every hook in the area, check that it is registered, fires through `dispatch.sh` with a real payload, and returns the documented exit code.
2. **Behaviour matrix.**
   - Execute each feature under each profile, plus empty, malformed, huge, unicode and concurrent input.
   - Do not trust declarations or docstrings.
3. **Mutation proof (verification-gap-lens).**
   - Work only in `<root>/src`. Restore each mutant with `git -C <root>/src checkout -- <file>`.
   - First write a target table into the report: guard `file:line` | mutation | test files run. Test files are what `grep -rl <guarded symbol or hook name> tests/` returns; when none, the row is a gap without running.
   - Canary first: one mutant per area that must turn red; if it stays green the harness is broken, and the tester stops and reports. Canaries: A removes a row from `GUARDED_HOOKS` in `src/claudekit/profiles.py`; B-E use the first table row whose test names the guard directly.
   - Each run's proof: the pytest summary line with a non-zero count, and `rootdir:` under `<root>/src`. A run with 0 collected or a rootdir elsewhere is invalid, not green.
   - A valid green mutant is a gap. Every gap records the exact mutation as a `sed` line or patch, so the main session can replay it on its own copy.
4. **Cross-feature interaction.**
   - Cumulative PreToolUse latency.
   - What an advisory timeout does when it fires.
   - Ordering between dispatch handlers.
5. **Docs vs behaviour.**
   - Every documented flag, exit code and profile claim in the area is checked by executing it.

## Known-open items (list, do not rediscover)
These come from `.ai/SESSION_STATE.md` and `.ai/CHANGELOG_AI.md`. A finding that matches one is tagged `known`, and still needs a one-line repro showing the item is still open.
- P7 mutation spot-checks not run.
- Takeover-mutex leftover `.claude.install.lock.takeover`.
- Per-handler timeout decision (dispatch.sh).
- Memory-budget owner settings step.
- `INDEX_CUT_LINES` UNVERIFIED.
- Agent-memory MEMORY.md scan follow-up.
- pytest/setuptools pin bump by 2027-03-01.
- Eval prereg follow-ups (mocha/rspec/TAP parsers, git-anchored hash, UTF-16, `--max-bytes`).
- `ck eval --k` forwarding is NOT known: #145 merged it, and Area D tests it.

## Rules for testers
- Read and execute only. Never edit the worktree or any repo checkout; edits and mutations happen only under `<root>`.
- Never run git write commands outside `<root>`.
- Never run the full suite.
- Never touch settings files, the real `~/.claude`, or other projects.
- No network calls besides what an existing test makes.
- Every finding needs:
  - a type: bug, gap or enhancement;
  - a severity: high, medium or low;
  - a file:line;
  - a self-contained repro: commands that start from a fresh `git archive 510331b2` copy made as in Scratch layout, never from the tester's leftover state, plus the observed output;
  - a suggested fix.
- No repro means no finding; it goes in "suspected", with the command tried and why it did not settle.
- Timeouts seen during the fan-out are "suspected" only (machine load).
- The report starts with a coverage table: every PR in the area | tested (which method steps) or not tested (reason). Then the mutation target table with the canary result, then findings.
- The reply is at most 300 words; the detail stays in the report.

## Consolidation (main session)
0. Before spawning: snapshot `git -C /Users/omarmokhtar/IdeaProjects/claudekit status --porcelain` to `/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/status-main-before.txt`. After all five reports:
   - `git -C /Users/omarmokhtar/IdeaProjects/claudekit-audit-ce status --porcelain` must show only untracked files under `.claude/plans/` (this plan, review and panel records);
   - the main checkout's status must equal the snapshot;
   - any `index.lock` under either gitdir is a finding.
   - `git -C <worktree> status` works through the worktree's `.git` pointer file (checked 2026-12-15). If it ever fails, check the pointer file and `git -C /Users/omarmokhtar/IdeaProjects/claudekit rev-parse worktrees/claudekit-audit-ce/HEAD` directly instead.
1. Re-run each claimed bug and gap repro on a fresh copy at `/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/main/src`. Findings that do not reproduce are dropped and noted. Then, with no agents running, time the Area D lead alone, three times: `cd <that src> && time PYTHONDONTWRITEBYTECODE=1 python3 -m pytest tests/test_install_signals.py -q -p no:cacheprovider`. Record the wall times against the 30 s limit.
2. Write `/Users/omarmokhtar/IdeaProjects/claudekit-audit-ce/.claude/plans/audit-ce-additions-2026-12-15.md` (worktree, untracked):
   - ranked bugs, then gaps, then enhancements, each with a repro, file:line and a fix sketch;
   - "known", "suspected" and "not tested" sections.
3. Report the top findings to the owner, who picks fix plans.
4. Before the worktree is removed, copy the findings file and this plan to `/Users/omarmokhtar/IdeaProjects/claudekit/.claude/plans/` as untracked files, next to the existing `audit-chaosengine-*.md`. This is the only write outside the worktree, and it adds untracked files only.

## Testing (how the audit itself is checked)
- Harness check: each area's canary mutant is red, with proof lines (non-zero count, rootdir in the copy). An area without a red canary is rerun, not reported.
- Coverage check: grep only the five report files (`grep -oh '#1[0-9][0-9]' <root A..E>/audit-*.md | sort -u`) and compare against `seq 101 170` minus the Not-assigned PRs (#123, #136, #170). Any PR missing from every report is a finding against that area, which is rerun for it.
- Isolation check: Consolidation step 0, with its expected output.

## Done when
- All five area reports are in. Each has a coverage table, a mutation target table and a red canary.
- Every listed bug and gap was reproduced by the main session; dropped ones are noted.
- The `test_install_signals` lead has three solo timings.
- The findings file exists, with known, suspected and not-tested sections.

## Rollback
No tracked file changes in any repo. Artifacts created, and how to remove each:
- `/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/` (copies, temp projects, reports): `rm -rf` after consolidation.
- Findings file, this plan and review records in the worktree: untracked; they go when the worktree is removed, after step 4 copies the first two out.
- Copies in `/Users/omarmokhtar/IdeaProjects/claudekit/.claude/plans/`: untracked; delete those two files to undo.

## Risks
- Testers running install.sh or tests could touch the live checkout. Mitigation: `git archive` copies with their own `.git`, `HOME` in scratch, and Consolidation step 0.
- Parallel targeted tests load the machine, which can cause timeout flakes. Mitigation: testers report timeouts as suspected only; the main session times them alone after the fan-out.
- Agent false positives. Mitigation: consolidation step 1.
