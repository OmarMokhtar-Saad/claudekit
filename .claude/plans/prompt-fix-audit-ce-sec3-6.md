## Objective
Finish sections 3-6 of `.claude/plans/audit-ce-additions-2026-12-15.md` (lines 79-114) in the claudekit repo. Base: origin/main 755b0cd5 (sections 1, 2, 8 done: #171-#179).
- Section 3 (enhancements): build, batched by file ownership (below).
- Sections 4-6 (known / suspected / not tested): re-run or write a repro first; only a confirmed repro becomes a fix row; the rest is written up with a one-line reason.

## Batches (no file is shared between batches)
- H hooks: read-dedupe, dod-stop-gate, loop-detect: A-F6, A-F7, A-F12, A-F19, A-F28. Worktree claudekit-ce2-hooks.
- I install.sh: D-D8, D-D9, D-D10. Worktree claudekit-ce2-install.
- S scripts: build-changelog C-N10, E-C1, E-C2, D-D14; D-D13b; `ck decide match` E-F2. Worktree claudekit-ce2-scripts.
- R session-start + review-risk: C-F7, C-N6. Worktree claudekit-ce2-runtime.
- G guards: B-F10 now; B-F6, B-F9 only after owner OK. Worktree claudekit-ce2-guards.
- P5 / P6 probes: read-only repro runs of sections 5 and 6 in temp copies; output = confirmed / not reproduced / not testable here.

## Done when
- Every row in sections 3-6 is fixed (red->green test that states the old behaviour; mutant killed for gaps) or written up with a one-line reason in the ledger `.claude/plans/audit-ce-fixes-status.md` (section "Sections 3-6").
- One PR per batch, changelog fragment, green on CI. Owner merges.

## Rules (carried over from prompt-fix-audit-ce-findings.md)
- Tier 3 files (hooks, security, install.sh) need a plan under `.claude/plans/` with `Files:`, reviewed >= 90 and recorded before edits.
- Branches from origin/main; stdlib-only Python; bash 3.2-safe shell; never hand-edit component counts.
- Never merge, push main, bypass a hook, edit settings / hook-registration (owner-only: give `! <command>` lines), touch `~/.claude`, or run fleet-sync against the real fleet.
- Owner's checkout (`~/IdeaProjects/claudekit`, branch fix/c1-glob-deny) has uncommitted files: never commit, stash or delete there.
- Tests run on the Pro (pytest on the Air is blocked). Latency numbers only from the idle Air via a plain timing script; Pro numbers at load 200-500 are invalid.
- Targeted tests via `ck-bg` only; full suites in the main session, one at a time.
- Settled, do not reopen: B-F4, D-D20, takeover lock leftover, A-F22, A-F9b, NoSuchTool ceiling 1500.
- Not attempted (write up): real-fleet runs, real Claude Code runtime behaviour, Windows paths.

## Stop and ask (owner)
Default hook behaviour changes (A-F6, A-F7, A-F19, A-F28, C-N6, dispatch per-handler timeout), guard scope (B-F6), B-F9 split, eval tamper-proofing, C-F10 fixtures, any settings edit.

## Original request
yes do sections 3-6 in parallel
