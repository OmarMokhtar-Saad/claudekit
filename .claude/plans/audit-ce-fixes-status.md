# Audit CE fixes: row status

Source: `audit-ce-additions-2026-12-15.md` (sections 1, 2, 8). Base: origin/main 510331b2.
Owner answers 2026-12-15: B-V1 block delete-main = YES; D-D17 re-record (~$1.36) = YES;
hook behaviour changes A-F1/F27, A-F2, A-F3/F4, B-F5 = APPLY ALL; B-F4 = keep by design.

Status values: fixed (PR #, merge commit), pending, written-up (reason).
Updated 2026-12-16: ALL DONE, #171-#179 merged. Commit-level detail is in each PR body.

## Batch 1: install + doctor: fixed, PR #173 (336fa9ae)
- C-F1 + A-F11 + A-F17 install .gitignore runtime state: fixed
- D-D2 doctor crash on wrong-typed / non-UTF-8 config: fixed
- D-D1 doctor --json warn rows missing from checks[]: fixed
- D-D3 fix_next "ck update" on failures it does not fix: fixed
- D-D11 (gap) _disambiguate suffix test: fixed (kills mutant)
- D-D13 plans/INDEX.md tracked though ignored: fixed

## Batch 2: validator + guards: fixed, PR #171 (5abb466f)
- B-F1, B-F2, B-E1, B-V1 (owner: yes), B-F5: fixed
- B-G1, B-F7, B-E2..E5 (gaps): fixed (tests kill mutants)

## Batch 3: Stop/PostToolUse hooks: fixed, PR #176 (7e48a655)
- A-F1 + F27, A-F2, A-F3, F4 (owner: apply): fixed
- A-F5, A-F8, A-F9 (A-F9b see open questions), A-F10, F18, F25: fixed
- A-F15, F16 (F16 under ECC_HOOK_PROFILE=strict only): fixed
- A-F20, A-F22 (fall-back-to-80), F23, F26: fixed
- A-D2 + B-BC5, A-D3, D11, LD5, BC3, MB2, MB3, MB4 (gaps): fixed (tests kill mutants)
- E-F1 session-model quoted --model arg: fixed
- A-F14 (gap) latency gate covers Bash and Edit payloads: fixed, PR #179 (755b0cd5).
  Baseline on idle Air M1 (Bash 1510, Edit 1890 ms; ceilings 4550/5700). Mutant: sleep 3.5 in a
  Bash-only hook -> Bash gate red, noop gate green. Limit: 3x misses regressions under ~3 s.

## Batch 4a: tasks, session-start, receipts: fixed, PR #174 (5f068e6c)
- C-F4, C-F5, C-F6, C-F2, C-F3, C-F11, C-F9: fixed
- C-N11, C-N12, C-H1..H4 (gaps): fixed
- C-F8: written-up (by design: src/claudekit ships only through the wheel)
- C-F10: written-up (known-open; mocha/rspec/TAP parsers need real runner fixtures)

## Batch 4b: review-risk, fleet-sync, scanners: fixed, PR #175 (818559ec)
- D-D12 = C-N2 (+C-N1), C-N3, C-N4, C-N5, C-N7: fixed
- C-N8 = D-D19, C-N9, C-FS1 (gap): fixed
- C-IC-a, C-IC-b, C-M22 (gap): fixed
- D-D20 atomic_io lock name: written-up (owner decision; no-uid name is deliberate for
  mid-upgrade exclusion, pinned by test_io_doctor)

## Batch 5: eval: fixed, PR #177 (441edc26)
- D-D16 (+D4, D15) prereg NaN/Infinity: fixed
- D-D5 (gap) prereg sample_size cap (1000): fixed
- D-D6, D7, D18 eval CLI flags (--replay refuses --json): fixed
- D-D17 re-record cassettes + fingerprint test: fixed. Record cost $1.94 (approved ~$1.36);
  verifier-ground-truth $0.61 vs $0.08 before.

## Batch 6: test hygiene, CI, docs: fixed, PR #172 (9966b16a)
- E-N1, E-F6, E-H1, E-L1, E-G1, E-F3, E-F4, E-F5, E-M129a, E-T5, E-D1..D5: fixed

## A-F13: settings fallback: fixed, PR #178 (a6d3aaee)
- A-F13 post-edit-diagnostics falls back to git top level, then pwd, when CLAUDE_PROJECT_DIR is unset. Settings edit applied by owner; test `tests/test_settings_project_dir_fallback.py` red on main (can't open file), green on branch; 636 targeted tests passed.

## Written up (no code change)
- B-F4 credential refusal on prose: by design (owner kept, 2026-12-15).
- A-D5, A-MB6: audit marks as note (near-equivalent mutant; needs a second uid).
- C-F8, C-F10, D-D20: see batches 4a/4b.

## Owner questions: settled 2026-12-16 (owner: "do the best" -> recommended picks)
- A-F22: keep fall-back-to-80 (merged). A typo should not clamp to an extreme budget.
- A-F9b: answered by the hooks docs (code.claude.com/docs/en/hooks): failed calls fire
  PostToolUseFailure (payload `error`, no `tool_response`), not PostToolUse. read-dedupe is on
  PostToolUse, so project hooks never see a failed Read. Managed-settings PostToolUse hooks can
  run on some failures with `tool_response` = the error string; `_failed`'s string-prefix
  branch already covers that. No code change.
- NoSuchTool latency ceiling: keep 1500 ms (measured ~340 ms even at load 30-210).
- D-D20: keep the shared lock name (mid-upgrade exclusion, pinned by test_io_doctor).
- A-F14: baseline measured on the idle Air (Pro load 170-590); PR #179.

## Sections 3-6 (2026-12-16, base origin/main 755b0cd5)
Scope + rules: `prompt-fix-audit-ce-sec3-6.md`. Worktrees ~/IdeaProjects/claudekit-ce2-<b>, branches fix/ce2-<b>.
Full suite: S ran locally (13945 passed). Owner pick 2026-12-16: for H, G, N and R the full suite is GitHub CI on the PR. I also ran it locally.

| batch | PR | fixed | write-ups |
|---|---|---|---|
| S scripts | #180 MERGED b22eca29 | C-N10, E-C1, E-C2, D-D14, E-F2 (E-D2/E-D4/E-D5 already fixed at base) | D-D13b: owner picked option A |
| I install.sh | #181 MERGED 4a526de4 | D-D8 (SIGQUIT/SIGHUP release lock + staging), D-D9 + D-D10 (pid-reuse and takeover tests) | - |
| H hooks | #182 MERGED aff3ea17 | A-F6, A-F7, A-F12 (read-dedupe); A-F6 + A-F28 (dod-stop-gate); A-F19 (loop-detect); E-D1..E-D3 (docs) | A-F12 shape in loop-detect |
| G guards | #183 MERGED ae5a9d59 | B-F6 (ref moves, remote deletes, history erase), B-F10 (git_checks header) | B-F9: owner option; index.lock: not reproduced under `git stash create` |
| N new bugs | #184 MERGED adda65f5 | 1 team-edit-gate malformed payload; 2 adapt non-UTF-8; 3 checkpoint-gate same-second race; 4 hook log beside hooks (lib.sh resolve_root); 5 CI workflow-policy tests; 6 docs | #123 COLUMNS, memory-budget, latency, A-F21, sidechain, eval prereg, resolve_root; row 7 dispatch timeout waits owner |
| R runtime | #185 (C-F7 only) MERGED dcdc4895 | C-F7. Split (owner pick): C-N6, flake_triage process-group kill, failure-classify tail read + 5 re-recorded cassettes parked on branch fix/ce2-runtime-ops cf9d6b9a (no PR) | tri-state mocha/rspec/TAP is fail-safe, no change; long-horizon-loop eval cost $0.40 -> $1.05-1.28 (3 tries, budget $1.00) blocks the ops part; eval spend $5.01 |
| R ops | #186 MERGED 16b1de46 | C-N6, flake_triage process-group kill, failure-classify tail read + 5 cassettes; rebased on dcdc4895, C-F7 dropped | owner pick 1: main cost $1.06 > $1.00, so long-horizon-loop budget 1.5, re-recorded PASS $1.05; per-eval caps in test_eval_replay; eval spend total $7.12 |
| B follow-ups | #187 MERGED 78c7aa10 | installer hook count via gen-docs `--count-hooks` (wheel ships gen-docs.py); closing NOTE says strict warns + exits 1; checkpoint-gate names missing git identity; backlog P2 eval prereg | NO_SNAP_SHIM in gate test 2 (unborn HEAD quirk, out of scope) |

Probe rows (p6/REPORT.md, p45/REPORT.md):
- PASS: #121, #131, #133, #106/#114 wiring, #127 CRLF + symlinks (by design), command-guard PATH branch, ck-allow-entropy/.gitleaksignore, install_signals, cg-scratch TMPDIR, #158/#160/#165 docs, #136, #170.
- NOT TESTABLE HERE: #123 runtime part, memory-budget 199/200, A-F21 8 MB payload, sidechain receipts, GNU find -mmin +0, latency (needs an idle machine), fleet-sync vs the real fleet, Windows / bash-3.2.
- OWNER PICKS 2026-12-16: dispatch per-handler timeout (N row 7) = BY DESIGN, no timeout, no code. Eval prereg tamper-proofing = DEFERRED (backlog write-up only).
- Takeover lock: skipped (settled).
- ADDRESSED by #187 (was OPEN, in no batch): installer prints "60 hooks" but docs say 56 (install.sh:510-516 counts shared libs); `ck doctor --strict` on a fresh install gives rc=1 (unset build/test/lint cmds + no jsonschema; installer says deliberate).
- Parked branch fix/ce2-runtime-ops still carries C-F7 (d411bc6d) and the full changelog fragment: after #185 merges, rebase it onto main dropping C-F7 and rename the fragment. Its 5 cassettes go stale again on any main change to ops scripts, agents, skills or fixtures.
- Finding from #184 CI (no code change): checkpoint-gate.sh denies every Tier-3 edit on a machine with no git identity ("could not tag the checkpoint"), because stash create / tag -a need user.name/email. Owner picked: name the cause. ADDRESSED by #187.
- "60 hooks" vs 56 re-checked on origin/main 2026-12-16: still open (AGENTS.md:7 says 56). Fixed in #187.
