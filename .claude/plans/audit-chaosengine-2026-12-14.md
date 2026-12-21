# ChaosEngine (ShaftHQ/chaosengine-harness) vs claudekit origin/main gap audit

Date 2026-12-14. CE clone: ce-src (depth 200, HEAD 2026-12-14, ~1109 commits visible, 1739 files). claudekit rev: origin/main.
Method: enumerated CE harness/hooks (23), harness/rules (18), harness/runtime (~190 modules), scripts/ci (34), evals, skills (40), workflows; probed claudekit origin/main with git grep on code (not plans); read ck files for the spot checks.
Caveat: CE is ~15x the size of claudekit and much of it is host/installer/Grok/Antigravity/Windows/design/job-search plumbing that claudekit (a Claude Code policy layer, stdlib, bash 3.2) deliberately does not have. Those are collapsed into SKIPPED rows. Probe hits by keyword are noisy; rows marked (probe) were judged from keyword hits plus a file read, not a full code read.
Stale-doc warning: plan Status lines in .claude/plans/plan-ce-*.md are mostly stale ("planned", "ready for review") although the code is on main. `.ai/BACKLOG.md:34-40` still lists the failure-fingerprint breaker as open; it is in fact shipped (reflection.py / reflection-gate.py).

## A. Ported ideas (verified in code on main)

| # | Idea | CE source | Status | claudekit evidence (origin/main) | Recommendation |
|---|------|-----------|--------|----------------------------------|----------------|
| 1 | Atomic writes + file lock | harness/runtime/atomic_io.py | DONE (CE later improved, see C) | .claude/operations/scripts/atomic_io.py (129 lines: atomic_write_text, file_lock, locked_update), tests/test_atomic_io*.py | none |
| 2 | Gate proven red on known-bad fixture | harness/rules/gate_proven_red.py (L74) | DONE | tests/gate_red_proof.py, gate_red_cases.py, tests/test_gate_proven_red.py (no blocking hook lacks a red proof; allow-list only shrinks) | none |
| 3 | Refuse git remotes with embedded credentials | rules/remote_credential_guard.py (L77) | DONE | src/claudekit/security/git_checks.py:40-55, tests/test_validator_remote_credentials.py | see C (CE later hardened credential parsing) |
| 4 | VERIFY-DROPPED: redo needs live-state receipt | rules/verify_dropped.py (L86) | DONE | .claude/hooks/retry-receipt-gate.py (blocking, exit 2, fail closed), dispatch-registry.json:62 PreToolUse Agent/Task, tests/test_retry_receipt_gate.py | none |
| 5 | Machine-readable session handoff receipt | runtime/handoff_receipt.py (#8054) | DONE (advisory wiring only) | src/claudekit/handoff_receipt.py (build/validate/show CLI), wired in commands/save-session.md:74 and resume-session.md:66, tests/test_handoff_receipt.py | Optional: have session-start validate the receipt automatically instead of relying on the command |
| 6 | Crash-safe resumable long tasks / checkpoint ledger | runtime/task_ledger.py, workflows/08-checkpoint-and-resume, durable-jobs.md (#8065) | DONE | .claude/operations/scripts/task-checkpoint.py, session-start.sh:389-396 lists unfinished tasks, tests/test_task_checkpoint*.py, test_session_start_resume.py | see C (CE ledger kept evolving) |
| 7 | Instruction-conflict scan (rules that contradict gates) | references/instruction-conflicts.json + runtime/instruction_mode.py | DONE | src/claudekit/instruction_conflicts.py/.json (rewritten for ck gates), wired into `ck doctor` main.py:973, tests/test_instruction_conflicts.py | none |
| 8 | Risk-scaled review budget + same-model different-lens review | ROADMAP #8063, #8055; runtime/review_contract.py | DONE | .claude/operations/scripts/review-risk.py (classify, lens rotation, prompt, state), reviewer-reference.md lens lines, commands/code-review.md, tests/test_review_risk.py, test_review_lenses.py | none |
| 9 | Tri-state test outcome (pass/fail/unmeasured; skips never pass) + flake triage | runtime/test_report.py, "skip is not pass" live task 012 | DONE | .claude/operations/scripts/tri_state_outcome.py, flake_triage.py, verification-before-completion/SKILL.md:55, tests/test_tri_state_*.py, test_flake_triage.py | none |
| 10 | Failure classification (rate limit, index.lock, etc.) | CE failure classes / pdca inputs | DONE (prompt+fixtures) | build-error-resolver.md, loop-operator.md, commands/build-fix.md, tests/test_failure_classify*.py, tests/fixtures/failure_samples.md | none |
| 11 | Failure-fingerprint circuit breaker (A4) | references/reflection-checkpoints.md | DONE (BACKLOG stale) | .claude/hooks/reflection.py (sha256 fingerprint, repeated-fingerprint trigger), reflection-gate.py PreToolUse blocking, Stop/SubagentStop/SessionStart advisory | Close the BACKLOG.md:38 item |
| 12 | Ceiling ratchet (no gate loosened without marker) | scripts/ci/ceiling_raise.py | DONE | scripts/check-ceiling-raise.py, CI step "No ceiling may rise without a named marker", tests/test_ceiling_raise*.py | none |
| 13 | Capability tiers, never vendor names (A2/A3) | references/model-routing.md, roles.md | DONE | .claude/model-policy.json, scripts/gen-model-policy.py, CI "Model policy matches agent frontmatter" | none |
| 14 | Per-file sha256 install receipts, fail-closed ownership (B1) | install.py | DONE | install.sh:956-994 (sha256 manifest), src/claudekit/cli/fleet.py, tests/test_install_receipts.py | none |
| 15 | Memory index budget warning | runtime/memory_*.py, context_budget.py | DONE (own design) | .claude/hooks/memory-budget.py (SessionStart/Stop), settings.json, tests | none |
| 16 | Repo hygiene gate (file size / stranded files) | scripts/ci/check_repo_hygiene.py, file_budget.py | DONE (hygiene), file_budget MISSING | .claude/operations/scripts/repo-hygiene.py, session-start.sh:169 hygiene line, tests/test_repo_hygiene.py, test_session_start_hygiene.py | see B (file_budget) |
| 17 | Test depth by plan Tier | harness/references/test-design.md | DONE (prompt-only, pinned by test) | tests/test_test_depth_by_tier.py; tester.md:47; planner-reference.md:45; reviewer-reference.md:75; test-driven-development/SKILL.md | Prompt-only; accepted |
| 18 | Eval pass@k / pass^k / flakiness; k forwarded | scripts/ci/chaos_engine_harness_eval_suite.py, runtime/significance.py | DONE | scripts/evalgrade.py:28 (pass_pow_k), run-evals.py, main.py:3157 `ck eval --k`, evals/ | see B (significance, golden corpus) |
| 19 | Eval pre-registration | evals/ experiments, CE prereg docs | DONE | scripts/evalprereg*.py, evals/prereg/README.md | none |
| 20 | Eval cassettes (record/replay) + held-out | evals/parity-fixtures, harness-suite | DONE (5 cassettes, advisory replay in CI) | evals/cassettes/*.json, CI evals job | BACKLOG says cassettes were quota-blocked; confirm recordings are current |
| 21 | Plan Files: freeze / scope freeze | runtime/scope_freeze.py, plan_gate.py | DONE (own design) | .claude/hooks/plan-gate.sh, plan-lib.sh | none |
| 22 | One-model-per-lens + council / perspectives | runtime/perspectives.py | DONE | skills/council | none |
| 23 | Heredoc / quoted-CLI-aware command validation | hooks/_prompt_and_ast.py, operation_boundary heredoc scanning | DONE (ck own) | src/claudekit/security/heredoc.py, shell_parse.py, tests/test_validator_heredoc.py | see C |
| 24 | Git destructive-op guards (push/restore/delete victims) | rules/operation_boundary.py, delete_guard.py, force_push_approve.py | DONE/PARTIAL | .claude/hooks/git_state*.py, command-guard.sh, security/git_checks.py, block-no-verify.sh | PARTIAL: no explicit owner-approval token for force push (CE force_push_approve); ck blocks outright. Acceptable. |
| 25 | Large unranged read deny | rules/large_read_deny.py | DONE | .claude/hooks/read-window-guard.py, tests/test_read_window_guard.py | none |
| 26 | Hook output filtering / spill | runtime/tool_output_store.py, token_economy.py | DONE | .claude/hooks/output_filter.py, output-filters.json, tests/test_spill.py, test_output_filter.py | none |
| 27 | Trace / OTel export | runtime/trace_recorder.py, genai_spans.py | DONE | tests/test_otel_export.py, src/claudekit/enforcement/ | none |
| 28 | Project map / harness map | runtime/harness_map.py | DONE | .claude/operations/scripts/project-map.py, tests/test_project_map*.py | none |
| 29 | Retro / flow ledger over rejections | runtime/retro_ledger.py, retro_cli.py | DONE | /flow-retro, agents/flow-analyst.md, .claude/knowledge/rejections | none |
| 30 | Supply-chain safety for skills / pinned actions | ROADMAP #8060, watch_upstream_pins | PARTIAL | CI "Every workflow action is SHA-pinned", skills/supply-chain-audit, security.yml (bandit, pip-audit) | see B (upstream pin watch) |
| 31 | Untrusted-ingest / injection scan | trust boundaries doc | DONE | .claude/hooks/untrusted-ingest-gate.py, injection-scan-gate.sh, prompt-injection-defense skill | none |
| 32 | Delegation receipt / report | runtime/delegation_receipt.py | PARTIAL | delegation-report.py (Stop), delegate-nudge.py (PreToolUse, advisory) | see B (delegation_gate) |
| 33 | Requirements intake / intent convergence | runtime/intake.py, intent_converge.py, skill requirements-intake | DONE (equivalent) | skills/request-shaping, spec-driven-development, commands/ask, clarify, specify | none |
| 34 | Deep research / explore KB | runtime/deep_research.py, explore.py | DONE | skills/deep-research, codebase-mapping, agents/explore | none |

## B. Gaps (PARTIAL / MISSING)

Ranked by value for claudekit.

| Rank | Idea | CE source | Status | claudekit evidence / gap | Recommendation |
|------|------|-----------|--------|--------------------------|----------------|
| 1 | Mechanical Definition-of-Done at Stop (verification, review, delivery, learning evidence) | hooks/guard.py + runtime/dod.py + rules/pre_done_bridge.py (A1) | MISSING | No blocking Stop hook; Stop hooks in settings.json are all advisory (reflection-gate Stop is advisory). BACKLOG.md:34 still marks it "blocked" on event log + dispatcher; both now exist (dispatch.sh, enforcement/eventlog.py, handoff receipt, tri-state) so the blocker is gone | Unblock: start with a narrow Stop gate that blocks only when the session edited code and no verification receipt (tri_state_outcome / handoff receipt) exists; fail-open, off under minimal profile. Highest value remaining gap |
| 2 | Repeat-failure PDCA cap: stop after two failures on same stage, write root-cause note | rules/pdca_cap.py | PARTIAL | loop-detect.py (advisory, identical calls only) and reflection-gate (fingerprint receipt) cover most; no required root-cause note artifact checked mechanically | Low effort: let reflection-gate demand the note schema before the next mutating call after a second same-fingerprint failure (it may already; verify) |
| 3 | Hook-path latency budgets in CI | scripts/ci/hook_latency.py + hook_latency_baselines.json | MISSING | No latency test on hooks; ck has hook-profiling skill and dispatcher only | Add a CI step timing dispatch.sh PreToolUse on a noop payload with a ceiling; cheap and protects the "hooks must be fast" promise |
| 4 | Known-red classification (test already red on origin/main is not blamed on the PR) | scripts/ci/known_red.py | MISSING | none | Medium value; add only if ck CI gets flaky/red-trunk episodes (fleet lessons say it does for others) |
| 5 | Delegation ladder receipt + PreToolUse writer gate | hooks/delegation_gate.py, runtime/delegation_receipt.py | PARTIAL | advisory only (delegate-nudge.py) | Keep advisory; a blocking gate conflicts with ck's "main session may edit" model. SKIP unless owner wants it |
| 6 | Diff-scoped test/e2e quality gate | rules/quality_gate_tests.py (#219) | PARTIAL | test-protect-gate.py, check-comment-replacement.sh, test_depth_by_tier cover test weakening/depth, not "diff touches code without touching tests" | Add advisory check in pre-push/verifier: changed src files with no changed test |
| 7 | Entropy-based secret guard on output/commit | runtime/secret_guard.py (Shannon entropy, MIN_ENTROPY_BITS 3.5, gitleaks ignore) | PARTIAL | ck has pattern-based secret flags (CI "un-flag a secret"), config-protection, no entropy detector | Add entropy fallback to the existing secret patterns in src/claudekit/security, advisory first |
| 8 | Dead-reference / thin-router / undefined-name CI checks | scripts/ci/dead_reference.py, check_thin_router.py, check_undefined_names.py | PARTIAL | tests/test_skill_references.py, test_stale_docs.py, ruff covers undefined names; "Component counts" CI step | Probably adequate; confirm test_skill_references fails on a missing references/ link (add a gate-red proof) |
| 9 | Hook dedupe / per-session daemon / fast path | hooks/hook_dedupe.py, hook_daemon.py, fast_path.py, read_dedupe.py | PARTIAL / SKIPPED | ck uses a single dispatch.sh with registry, batch-reads-nudge.py; no read-dedupe hint (3rd overlapping read) | read_dedupe hint is small and useful for token cost; daemon is SKIP (bash 3.2, no resident process) |
| 10 | Failure-class driven memory (org lessons, learning counters, prompt_evolve, meta_optimize) | runtime/org_lessons.py, learning*.py, prompt_evolve.py, meta_optimize.py | PARTIAL | continuous-learning skill, /learn, reflection ledger, flow-retro; no auto prompt evolution | Skip auto-evolution (human-gated is ck's design); maybe none |
| 11 | Pre-done self review skill | skills/pre-done-self-review, runtime/pre_done_review.py | PARTIAL | verification-before-completion skill + verifier agent cover it | Fold CE checklist items into verification-before-completion if any are new; low value |
| 12 | PR/CI watch after push (terminal fast-red) | runtime/pr_watch.py, scripts/agents/watch_pr_checks.py | MISSING | none (ship/steward skills are outside the repo) | Add `gh pr checks --watch` guidance to git-workflow/finishing-a-development-branch; no code needed |
| 13 | Golden-task corpus + guard replay + conformance matrix | evals/golden-tasks/corpus.json, evals/guard_replay.py, conformance-matrix.json, live-tasks/001-016 | PARTIAL | ck has 6 eval definitions and `ck replay` for event logs; no corpus of "guard must block X" live tasks | Convert CE live-tasks 009, 010, 011, 012 (secret block, merge gate block, exit-2 compensating, skip-is-not-pass) into ck hook cases (many already covered by gate_red cases) |
| 14 | Significance test for eval A/B | runtime/significance.py, evals/experiments/*-ab | MISSING | evalgrade has pass@k only | Low priority; add only if ck starts A/B-comparing prompts |
| 15 | Env doctor for test environment | scripts/ci/env_doctor.py | PARTIAL | ck doctor checks kit health, not test-env readiness | Optional |
| 16 | CE skills with no ck counterpart: test-engineering family (api-integration, unit/component, web-e2e, mobile, database, non-functional, test-env-setup), requirements-intake/work-item/product-discovery, mcp-cli ("prefer CLI over MCP"), architect, incident-rca, sre-operations, docs-hygiene, git-cleanup, technical-presentations | harness/skills/* | PARTIAL | ck has tester agent, ai-agent-testing, defect-pinning, property-based-testing, incident-response, monitoring-observability, performance-guidelines, spec-driven-development. No mobile/DB/web-e2e/API test skills in repo (user-level api-case-design exists outside repo) | Candidates by value: mcp-cli guidance as a short note in mcp-integration skill; web-e2e/API testing skills if ck is used on those stacks. Others skip |

## C. Ported by claudekit, later improved by ChaosEngine (last ~60 days)

| Item | CE improvement (commit date) | ck state | Recommendation |
|------|------------------------------|----------|----------------|
| atomic_io | 4 commits, last 2026-12-12 "harden memory brain, retro persistence, hook engine": reentrant per-path thread locks, lock-depth tracking, Windows msvcrt lock path, nonce temp names | ck file_lock is simpler (129 lines); no in-process re-entrancy | Low: adopt the re-entrant thread-lock only if ck gets threaded callers |
| task_ledger / checkpoints | 13 commits, last 2026-12-14 (#859-#868, isolate hygiene task checkpoints, project-scoped mutable stores, 4-signal progress stall detection replacing fixed timeouts) | ck task-checkpoint.py is the 2026-12 port, no stall detection | Medium: 4-signal stall detection could improve loop-operator; evaluate |
| Command boundary / heredoc scanning | #855 WS-1 (2026-12-14): harden heredoc boundary scanning across operation_boundary and delete_guard; shared quoted-CLI strip + inline-Python AST checks | ck has own heredoc.py/shell_parse.py with differential tests vs bash | Re-run ck differential tests against CE's new heredoc fixtures (tests/scripts in CE) |
| Credential-in-command detection | 2026-12-11 delegation_cycle.py: balanced RHS extraction, template-expression (${{ }}) aware parsing to cut false positives | ck regex in git_checks.py:40-55 is URL-only (clean) | None needed unless false positives appear; ck rule is narrower |
| instruction_mode / conflicts | 4 commits to 2026-12-08 (doctor stays advisory with installer warnings; #683) | ck scan is the original port | Low: check that ck doctor treats conflict hits as advisory (it prints warnings: matches) |
| ceiling_raise | last 2026-12-04, +gate-change evidence requirement (#467/#469) | ck marker-based | Low |
| update check dedupe | 2026-12-14 once-per-session update gate | n/a (ck has no update check) | none |

## D. Deliberately skipped / out of scope for claudekit (SKIPPED-on-purpose)

- Host adapters and parity (Codex, Gemini, Grok, Antigravity, OpenCode, Cursor): CE harness/hosts*, plugin-adapters, agent-plugins, host-parity-matrix. ck is Claude Code first; only AGENTS.md mirror is kept (scripts/gen-agents-mirror.py).
- Installer program (bootstrap.py, install.ps1/sh parts, Windows shims, installer UX, user-scope self-heal, brand logo, ce_ui): ck has its own bash 3.2 install.sh with receipts.
- Windows CI, hook daemon, Python 3.14 re-exec, win_fs: ck targets macOS/Linux bash 3.2.
- Local runtimes / local-agency / grok-host-hardening / omniroute / ponytail vendor: model-hosting concerns; ck has "no model client" boundary (RESEARCH.md).
- Design skills addon, job-search addon, technical presentations, brand, guide-video: product add-ons.
- Ethics attestation, consent stops (CDP browser profiles), radio silence, honesty rules, client-name scrub, public_facts: CE-specific governance; constitution skill covers ck's version.
- mega_pr / worker_budget / status_board / kanban / owner-consult: CE multi-worker fleet controls; ck has /spawn, coordinator, requesting-code-review "Mega-PR" section.
- Stage-gates JSON, ce_version, installer contract cells, upstream pin watcher: CE release mechanics. (Upstream pin watching would only matter if ck pinned third-party assets.)
- Memory brain / mempalace / brain_bridge / retrieve router: CE's memory stack; ck uses memory-first.py + agent-memory.

## E. Spot-check log (DONE claims verified in code, not plans)

1. retry-receipt-gate: file read; exit 2 on redo verb without RECEIPT_LINE, fail closed on malformed payload; registered at dispatch-registry.json:62 (note: not listed separately in settings.json because dispatch.sh PreToolUse routes it); test file exists.
2. instruction_conflicts.json: read; IC-01 --no-verify rule present; main.py:973-979 wires scan into doctor.
3. task-checkpoint.py + session-start.sh:389-396: read; subcommands via add_subparsers (start/list etc.), session start lists max 3 unfinished.
4. review-risk.py: read header and LENS_ORDER = (correctness, regression, security, operator); tests list rotation/budget/prompt cases.
5. git_checks.py:40-55 credential URL regex plus _CRED_REASON; tests/test_validator_remote_credentials.py has refuse/pass/loose-match cases.
6. gate_red_proof.py docstring and test_gate_proven_red.py (4 tests incl. "no blocking hook lacks a red proof").
7. main.py:2340/3157: `--k` forwarded for `ck eval`; scripts/evalgrade.py has pass_at_k and pass_pow_k.
8. handoff_receipt.py: build/validate functions; save-session.md:74 and resume-session.md:66 call it.
9. reflection.py: fingerprint (sha256 over low-cardinality fields) and repeated-fingerprint checkpoint.

## F. Counts

Section A: 34 ideas, 31 DONE, 3 PARTIAL/DONE-with-caveat (rows 5, 24, 30, 32 carry small caveats). Section B: 16 gaps (1 MISSING high-value: Stop DoD gate; 3 MISSING: hook latency, known-red, PR watch; 1 MISSING low: significance; the rest PARTIAL). Section C: 6 items CE improved after the port. Section D: 9 SKIPPED groups.
