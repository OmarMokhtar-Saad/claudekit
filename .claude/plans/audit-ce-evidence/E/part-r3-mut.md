
# ROUND 3 (continuation; appended)
Setup: fresh `git archive 510331b2` copies, each `git init` + base commit, under `<root>`: `r3/` (mutations) and `r4/` (finding replays). `<root>`=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E. Env: `env3.sh`/`env4.sh` (PATH shim, HOME=<root>/home, PYTHONDONTWRITEBYTECODE=1, PYTHONPATH=<root>/rN/src). Isolation proof: `python3 -c "import claudekit;print(claudekit.__file__)"` -> `<root>/r3/src/claudekit/__init__.py` and `<root>/r4/src/claudekit/__init__.py`. Python /usr/local/bin python3.12.8 (system /usr/bin/python3 is 3.9, not used; earlier rounds used 3.12 too), pytest -p no:cacheprovider. Every run below printed `rootdir: <root>/r3` and a non-zero count. Mutations driven by `<root>/mut.sh` + `<root>/mut.py` (exact-string replace, then `git checkout -- file`, tree clean after each).
Unmutated baseline (r3): 7 CI/changelog/conftest files `128 passed`.
Note: a previous tester's `trace2.sh` pytest (4 procs, `-n 4`) was still running in `<root>/src` at the start of round 3; I did not touch `<root>/src` and did not stop it.

## Mutation table (round 3, all run)
| # | guard file:line | mutation (exact) | tests run | result |
|---|---|---|---|---|
| T0 canary | ci.yml:200 ruff step | `run: ruff check ...` -> `run: true # MUTANT` | test_ci_job_layout.py | RED 1 failed/53 (round 2) |
| T1 | ci.yml:18 cancel-in-progress | `${{ github.event_name == 'pull_request' }}` -> `true` | test_ci_workflow_gates, test_ci_parallel_suite, test_ci_job_layout | RED: `1 failed, 76 passed` test_ci_concurrency_cancels_only_pull_requests |
| T1b | ci.yml:17 group push-sha term | drop `(github.event_name == 'push' && github.sha) \|\| ` | same | RED: `1 failed, 76 passed` same test |
| T2 | ci.yml:176 `--cov-fail-under=85` | -> `=0` | test_ci_parallel_suite, test_ci_job_layout, test_ci_workflow_gates | RED: `1 failed, 76 passed` test_coverage_second_pass_combines_and_checks_floor_once |
| T3 | ci.yml:296 SHA-pin step `exit 1` (2nd `exit 1` in file) | -> `exit 0` | test_ci_job_layout, test_ci_workflow_gates, test_ci_parallel_suite, test_ci_versions_job | GREEN `83 passed` = GAP (G1 confirmed) |
| T3a | ci.yml:266 permission-bypass grep `exit 1` | -> `exit 0` | test_ci_job_layout, test_ci_workflow_gates | GREEN `63 passed` = GAP |
| T3c | ci.yml:308 `@latest` MCP-pin `exit 1` | -> `exit 0` | same | GREEN `63 passed` = GAP |
| T3d | ci.yml SHA-pin regex | `[0-9a-f]{40}` -> `[0-9a-f]{4}` (pin check accepts 4-hex "SHA") | all 9 test files that mention `workflows` (727 tests, 221 s) | GREEN for the guard: `1 failed, 726 passed`; the one failure is test_fleet_skill_phase_a::...ops_engine_is_actually_clean (FileNotFoundError 'ruff': ruff not on my isolated PATH; fails identically with no mutation = harness env, not a catch) = GAP |
| T4a | build-changelog.py:219 `_released` README exemption | `if p.name != README` -> `if True` | test_changelog_check, test_changelog_release | RED: `1 failed, 42 passed` test_released_passes_on_missing_folder_and_readme_only |
| T4b | build-changelog.py:104 symlink reject | drop `entry.is_symlink() or` | same | RED: `1 failed, 42 passed` test_symlink_is_an_error |
| T5 | tests/conftest.py:37 PYTHONPATH export | line -> `pass` (PYTHONPATH UNSET in the run) | test_conftest_src_path | RED: `1 failed, 1 passed` test_subprocesses_inherit_this_checkouts_src. NOTE: with PYTHONPATH set in the caller env (as in all other runs of this audit) the same mutant stays GREEN (28 passed): the guard is only provable with PYTHONPATH unset |
| T5b | tests/conftest.py:35 sys.path.insert | -> `pass` (PYTHONPATH unset) | test_conftest_src_path | killed by collection error `ModuleNotFoundError: claudekit` (no install here; with the editable install it would import the main checkout instead) |
| T6 | security.yml:17-18 concurrency | `cancel-in-progress` -> `true` | test_ci_workflow_gates (reads SEC), test_ci_job_layout, test_ci_parallel_suite, test_ci_versions_job | GREEN `83 passed` = GAP (L1) |
| T6b | security.yml:17 group | `pull_request.number \|\| github.ref` -> `github.workflow` | same | GREEN `83 passed` = GAP (L1) |
Canary red as required (T0, T1), harness valid.
