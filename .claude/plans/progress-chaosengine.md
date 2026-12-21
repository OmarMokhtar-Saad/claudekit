# Progress: ChaosEngine audit fixes (session goal, started 2026-12-13)

Owner request 2026-12-13: "add them all in progress file then start as a goal take each one plan review implement and use parallel subagents"
Audit (durable copy): .claude/plans/audit-chaosengine-2026-12-13.md (sections 1 = confirmed gaps, 2 = tiers).
Flow per package: planner writes plan in its own worktree -> reviewer >= 90 -> plan-implementer builds -> main session checks diff + targeted tests -> PR (never merge main, G-001). Full suite one at a time on the Pro (G-035).
Status values: todo | planning | review | building | checking | PR #n | merged | owner

| Pkg | Items (audit gap # / top #) | Repo | Branch / worktree | Status |
|---|---|---|---|---|
| P1 Atomic writes | gap1, top8: fleet-sync.py:232-234 + :385-387 via write_atomic; write_atomic fsync file + dir; lock on settings merge | claudekit | ce/p1-atomic | MERGED (#107) |
| P2 CI gates | gap2, gap3, gap4, top12, top13: security.yml drop `|| true`; ci.yml concurrency; ceiling-raise detector vs base revision (claudekit baselines) | claudekit | ce/p2-ci | MERGED (#104) |
| P3 Install + doctor | gap9, top9: ck doctor --json + one fix-next per failure; install.sh flock + INT/TERM/EXIT cleanup of staging | claudekit | ce/p3-doctor | MERGED (#110) |
| P4 Git safety guards | gap5, gap6, top5: delete guard (rm/git clean/reset on dirty/unpushed work), mutating git stash guard with shared worktrees, pre-rebase guard. Check plan-work-loss-protection.md first | claudekit | ce/p4-git-guards | MERGED (#109) |
| P5 Hook wiring | gap7, top4, top10: wire loop-detect.py; test that every hook file is wired or RETIRED; fail-closed hook event set | claudekit | ce/p5-hook-wiring | MERGED (#106) |
| P6 Memory budget | gap8, top1: always-loaded byte budget + shrink-only ratchet (check-context-floor.py); then trim MEMORY.md under budget | claudekit + memory dir | ce/p6-memory-budget | MERGED (#111) |
| P7 Test result integrity | top2, top7, top14: tri-state pass/fail/unmeasured (skip never passes); unchanged-test rerun block; flake triage (3x isolated rerun, quarantine record) | claudekit | ce/p7-test-integrity | MERGED (#108) |
| P8 Failure classifier | top6: non-product failures (env/infra/flake) kept out of the fix loop | claudekit | ce/p8-failure-class | MERGED (#102) |
| P9 Eval pre-registration | top3: write expected result + metric before an A/B run; report compares to it | claudekit | ce/p9-prereg | MERGED (#105) |
| P10 Project map | top11: lazy one-line-per-file harness map | claudekit | ce/p10-map | MERGED (#103) |
| P11 Test depth by risk | top15: test-design depth chosen by change risk (skill/plan template) | claudekit | ce/p11-test-depth | MERGED (#101) |
| P12 Pocket desktop PATH | hardening (owner bug itself fixed 12-12 by fb1eb36+6dc3959): local-host login PATH; ck missing = failed step; name missing binaries | pocket-sessions | ps/ce-p12-path | MERGED (#50) |
| P13 opencode.json key | gap10: move key to env var; rotate | user file | - | owner (rotation is owner-only; value never printed) |

Not in this goal (Tier 2/3, 330+ rows, 192 unverified): pick next batch from the audit after these land.

## Log
- 2026-12-13: progress file written; packages P1-P12 start in parallel.
- 2026-12-13 (session 2): 12 planners launched in parallel (P1-P12); status -> planning.
- 2026-12-13: P1, P10, P11 plans written; reviews running. Found (P10 planner, confirmed by reading): .claude/hooks/session-start.sh:166-181 on origin/main nests the repo-hygiene block inside the graph check else-branch, so hygiene runs only when no project-graph.json exists. bash -n passes; logic bug. Follow-up fix, protected hook file: owner-approved.
- 2026-12-13: Phase 0 searches run by main session for all packages (no rule match): .claude/plans/phase0-chaosengine-2026-12-13.txt. Reviews: P1 90 cond, P10 91, P11 86 revise; P2/P3/P5/P12 in review.
- 2026-12-13 (session 3): P3 86, P4 86, P6 86, P8 88, P12 88 all REVISE; P5 91, P11 r2 92 approved. Fix planners running; P7 replanning; P9 review running.
- 2026-12-13 (session 4): recorded P2 91, P11 92, P3 r2 92, P10 r2 94, P12 r3 92. P7 plan done (Files inlined), panel running; P4/P6/P8/P9 r2 reviews running.
- 2026-12-13 (session 4): recorded P4 r2 93, P6 r2 92, P8 r2 93, P9 r2 92, P7 r1 86 REVISE. All but P7 approved; owner decisions batch next.
- 2026-12-13 (session 5): P7 r2 93 APPROVED + owner defaults; P1/P2/P5/P6a/P8/P9/P10 built (targeted green); P3/P7 built, P4 building; P11 full suite running; P12 = PR #50.
- 2026-12-13 (session 6): P4 built (git_state only_on_branch fix); P11 suite 12122 passed / 3 failed, all 3 also fail on base 5812f160 (install_signals timing flake, super_linear git regex) -> P11 = PR #101. P8 suite running.
- 2026-12-13 (session 6): P8 = PR #102 (lint-baseline ratchet raised for build-fix/loop-start). Same ratchet raised in P10 (index.md 123) and P9 (eval.md 142), Files: amended. P10 suite running.
- 2026-12-13 (session 6): P10 = PR #103 (mypy list annotations fixed after suite). P2 gate (check-ceiling-raise) watches lint-baseline.json: P8/P10 carry Ceiling-Raise trailers; P9 needs one. P2 mypy fix (literal_eval Optional). P2 suite running.
- 2026-12-13 session 7: P11 merged (#101). All 10 other claudekit packages have PRs (#102-#111), main merged in, CI running. P12 = pocket-sessions PR #50. P13 owner.
- 2026-12-13 session 8: all P1-P12 PRs merged (#101-#111, pocket-sessions #50). Only P13 (owner key rotation) remains.

# Round 2: ChaosEngine gap audit 2026-12-14 (session goal, started 2026-12-14)

Owner request 2026-12-14: "add them in progress file and start a goal to finish them all in parallel plan review implement"
Audit (durable copy): .claude/plans/audit-chaosengine-2026-12-14.md (B = gaps, C = CE improved later, D = skipped). Rows marked "(probe)" are keyword matches: each planner re-checks its gap on origin/main in Phase 0.
Flow per package: planner (own worktree, branch off origin/main) -> reviewer >= 90 -> plan-implementer builds -> main session checks diff + targeted tests (incl. test_gate_proven_red, test_hook_inventory, test_structure) -> PR. Never merge main (G-001). Tier 3 (src/claudekit/security) = recorded approval + plan-implementer only. Hook registration in settings.json is owner-only: Stop gates ship UNWIRED with a pending-settings fixture. Docs package Q10 lands last (owns BACKLOG + plan Status lines). After each merge: merge main into open branches, rerun gen-docs.py.
Status values: todo | planning | review | building | checking | PR #n | merged | owner | skipped (eval said no)

| Pkg | Items (audit row) | Branch / worktree | Status |
|---|---|---|---|
| Q1 DoD Stop gate | B1: fail-open Stop gate, blocks session end when code was edited and no verification receipt; stop_hook_active escape; ships unwired (owner wires; "Stop stays fail open" owner decision surfaced) | ce/dod-stop | PR #154 (verifier 94) |
| Q2 Hook latency CI | B3: time dispatch.sh PreToolUse on noop payload, median of N, generous ceiling, proven able to fail | ce/hook-latency | MERGED (#152) |
| Q3 Repeat-failure root-cause note | B2: reflection-gate demands a root-cause note after 2 same-stage failures, checked mechanically | ce/pdca-note | owner (plan: no change needed; reflection-gate.py:382-399 + reflection.py record_receipt already do it; close B2 as DONE) |
| Q4 Entropy secret advisory | B7: Shannon-entropy fallback beside existing secret patterns, advisory first (Tier 3) | ce/entropy-secret | PR #157 (verifier 91, mypy clean) |
| Q5 Source-without-test advisory | B6: changed src files with no changed test -> advisory in verifier/pre-push path | ce/src-no-test | PR #156 (verifier 92) |
| Q6 Read-dedupe hint | B9: advisory hint on 3rd overlapping read of the same file range | ce/read-dedupe | PR #153 (verifier 93) |
| Q7 Known-red classifier | B4: test already red on origin/main is not blamed on the PR (extends P8 failure classes) | ce/known-red | skipped (eval said no: CE known_red.py is a lookup with no producer; no red-trunk episode recorded; deferred until 2 main reds in 30 days) |
| Q8 Validator vs CE fixtures | C heredoc #855 fixtures + B13 live-task guard cases 009-012 as tests; split test_validator_differential.py (294) and test_validator_vs_bash.py (324) under 200 | ce/validator-ce-fixtures | PR #155 (verifier 96, SPLIT OK) |
| Q9 Stall detection eval | C task_ledger 4-signal stall detection for loop-operator/task-checkpoint; may end "skip" | ce/stall-detect | skipped (eval said no: CE stall logic is jobs.py supervisor, not task_ledger; snapshot f9adee9b includes #859-#868) |
| Q10 Docs (lands last) | BACKLOG.md:34/:38 drift, plan-ce-* Status lines, B12 PR/CI watch guidance in git-workflow/finishing-a-development-branch, B11 fold new pre-done checklist items, B8 confirm test_skill_references fails on a miss | ce/docs-round2 | PR #158 (reviewer 91; B8 proven red on a dead link) |

Not in this goal (audit recommends skip or optional; owner can add): B14 eval significance test (no A/B use yet), B15 test-env doctor (optional), B5 blocking delegation gate (conflicts with main-session-edits model), B16 CE skill families (only if those stacks matter), B10 auto prompt evolution (ck is human-gated), B9 hook daemon (bash 3.2), A24 force-push approval token, A30 upstream pin watch, A16 file_budget, C atomic_io re-entrant locks / credential parsing / doctor advisory / ceiling-raise evidence (low).

## Log (round 2)
- 2026-12-14: audit copied, round 2 table written; worktrees + planners Q1-Q9 launched in parallel.
- 2026-12-14: Q2 + Q6 APPROVED 93 -> plan-implementers running; Q1 + Q8 revised -> round-2 review; Q4 (91, critic majors) + Q5 (84) planners revising.
- 2026-12-14 (session 9c6fa3c5): 7 planners Q1,Q2,Q4-Q8 died without plans; relaunched. Q3 -> owner, Q9 -> skipped.
- 2026-12-14: Q2 PR #152. Q1/Q8 round 2 = 92 and built; Q6 built; verifiers on Q1/Q6/Q8; Q4/Q5 round-2 reviews running.
- 2026-12-14: PRs #153 (Q6), #154 (Q1), #155 (Q8) opened; Q4 (94) + Q5 (93) approved, implementers running.
- 2026-12-14: PRs #156 (Q5), #157 (Q4) opened. All code packages are in PR; Q10 docs waits for merges.
- 2026-12-14: CI: #156 mypy red fixed (91d7c431); #152 install_signals timeout rerun (unrelated). Q4+Q8 merged together: no XPASS. Q8 count corrected to 20 rows / 25 xfails. Q10 waits on owner OK (G-008 skill writes) + merges.
- 2026-12-14: research (official docs + gitleaks/detect-secrets/superpowers) done. Q5/Q6 already match; no code change. Q1 matches too; open owner choice: require the latest TEST receipt to have passed, and wire the gate? Q4: kebab/snake/dotted names gave false positives; fix = vendor the gitleaks v8.30.1 stopword list (MIT) with a hybrid match (short cores match whole segments only), plan-ce-entropy-stopwords.md, review round 1 REVISE 84, revised. Q8: kept the quoted-literal pins, because a pattern that also matches unquoted values would flag code like password = fn(). Q2 merged. Q10 PR #158.
- 2026-12-14: CI self-scan fixes: TestSelfScanIsClean flagged quoted literal assignments in committed files. #155 6b1d8e84 (test builds the quote with chr(34)), #157 f806bb4a (plan writes the quote as <q>). Both pushed.
- 2026-12-14: owner accepted all recommendations. Q1: require the latest TEST receipt passed + wire dod-stop (fail-open). Q2: 5-10 s timeout on advisory PostToolUse hooks. Q3: B2 closed as DONE. Q4: entropy stays advisory (revisit only on measured ~0 FP). Q6: wire read-dedupe as a trial in claudekit. Q8: heredoc "ask, don't parse" tier queued, low priority. Follow-up plan after #154-#158 merge.
- 2026-12-14: Q4 stopwords: plan APPROVED 93 (round 3), built, verifier PASS 87; added short-segment test (entropy.py:120 was uncovered; mutant proven). Full suite 13375 passed (2 install_signals timeouts under load, pass alone). c80f43d3 + main merge e46d39a0 pushed to #157. Q4xQ8 merged: 154 passed, 25 xfailed, no XPASS. #153 MERGED; #154 conflict (test_structure UNWIRED) resolved + gen-docs, 82768f50 pushed. macOS "fails" on #154/#156 were cancelled jobs; reruns started.
- 2026-12-14: owner OK to reap ce worktrees after merge. Reaped read-dedupe + hook-latency (merged; ignored logs/state backed up to ~/.cache/ck-worktree-backups/2026-12-14/). Pending reap after merge: dod-stop, validator-ce-fixtures, src-no-test, entropy-secret. docs-round2 reaped after #158 merged. Kept (G-003, untracked plans not in main): known-red, pdca-note, stall-detect.
- 2026-12-14/15: owner merged #162 (Q1 latest-test-must-pass), #163 (entropy perf flake), #164 (apply_advisory_timeouts.py), #165 (Q3/Q7/Q9 skip-verdict plans) and #167 (dod-stop-gate wired on Stop, advisory registry row). Reaped known-red, pdca-note, stall-detect, dod-require-pass, backlog-heredoc (12-14) and dod-wire, dod-stop, entropy-secret, src-no-test, validator-ce-fixtures (12-15; backups in ~/.cache/ck-worktree-backups/2026-12-15/). #166 merged 37529bb5 (advisory timeouts + read-dedupe wired); advisory-timeouts worktree reaped. All CE follow-up PRs merged. Owner questions open: Q1 block when no test ran at all? add dod-stop-gate to GUARDED_HOOKS?
- 2026-12-15: ce-dod-guarded (owner Q2) PR #168 opened at 0f7ab0d6; review r2 APPROVED 94; suite 13583 passed (2 install_signals flakes). Reap worktree after merge.
- 2026-12-15: #168 MERGED f0fc32c6 (squash, tree-equal to 0f7ab0d6); ce-dod-guarded worktree+branch reaped; ignored files in ~/.cache/ck-worktree-backups/2026-12-15/ce-dod-guarded/
- 2026-12-15: #169 merged (squash 99a9195f, tree = tip 92655587): brief-contract-gate + loop-detect declared in GUARDED_HOOKS; scanner models get(ENV,"standard") != X; Strict/ strict no longer enable the brief gate. Worktree reaped; ignored files in ~/.cache/ck-worktree-backups/2026-12-15/ce-guard-brief-loop/.
