## #112 fix(ci): clear new shellcheck warnings and stale plan INDEX on main
.claude/hooks/command-guard.sh
.claude/plans/INDEX.md
install.sh
tests/test_command_guard_crash.py
tests/test_install_signals.py
## #115 ci: run one macOS job on PRs and the suite in parallel
.claude/plans/INDEX.md
.claude/plans/plan-ci-faster-tests.md
.github/workflows/ci.yml
CHANGELOG.md
tests/conftest.py
tests/requirements.in
tests/requirements.txt
tests/test_ci_parallel_suite.py
tests/test_install_signals.py
tests/test_security_hardening.py
## #116 fix: CE follow-ups (hygiene nesting, decide match, worktree src)
.ai/CHANGELOG_AI.md
.claude/hooks/session-start.sh
.claude/plans/INDEX.md
.claude/plans/plan-ce-followups.md
CHANGELOG.md
src/claudekit/cli/main.py
tests/conftest.py
tests/test_conftest_src_path.py
tests/test_decisions.py
tests/test_session_start_hygiene.py
## #121 test(reflection): stop the suite rewriting a tracked ledger entry
tests/conftest.py
tests/test_reflection_ledger.py
## #122 fix(ci): bandit B613 and Linux session-model argv
.claude/hooks/session-model.py
.claude/operations/scripts/project_map_extract.py
tests/test_project_map_bidi.py
tests/test_session_model_argv.py
## #129 test(ci): run plain concurrency-guard cases in-process
.claude/plans/INDEX.md
.claude/plans/plan-ci-fewer-jobs.md
CHANGELOG.md
tests/test_concurrency_guard.py
## #130 ci: merge eight check jobs into one and run Linux 3.12 once
.ai/ARCHITECTURE.md
.ai/DEPENDENCIES.md
.github/workflows/ci.yml
.github/workflows/security.yml
CHANGELOG.md
tests/test_ci_job_layout.py
tests/test_ci_parallel_suite.py
tests/test_shell_lint.py
## #133 test: mutate a copy of the protected guard, not the live file
CHANGELOG.md
tests/test_delivery_contract_smoke.py
tests/test_protected_differential_gate.py
## #158 docs(skills): CI watch loop, done-checklist items, backlog drift (CE Q10)
.agents/skills/finishing-a-development-branch/SKILL.md
.agents/skills/git-workflow/SKILL.md
.ai/BACKLOG.md
.claude/plans/plan-ce-docs-round2.md
.claude/plans/plan-ce-hook-latency.md
.claude/skills/finishing-a-development-branch/SKILL.md
.claude/skills/git-workflow/SKILL.md
.claude/skills/verification-before-completion/references/gate-and-traps.md
changelog.d/ce-docs-round2.md
## #160 docs(backlog): queue heredoc ask-don't-parse validator tier
.ai/BACKLOG.md
## #161 test(command-guard): write mutation hooks to tmp, not the repo tree
tests/test_command_guard_crash.py
## #163 test(entropy): scale perf budget when coverage traces the run
tests/test_entropy_stopwords.py
## #165 docs(plans): record skip verdicts for CE Q3/Q7/Q9
.claude/plans/INDEX.md
.claude/plans/plan-ce-known-red.md
.claude/plans/plan-ce-pdca-note.md
.claude/plans/plan-ce-stall-detect.md
