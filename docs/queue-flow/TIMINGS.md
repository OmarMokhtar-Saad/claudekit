# Queue flow timings (G0)

The full claudekit suite (`pytest tests/`), run 3 times on the MacBook Pro, one at a time,
in a fresh worktree at 9e2231a, on 2026-12-20.

| Run | Wall time | Result |
|-----|-----------|--------|
| 1 | 3467 s (57.8 min) | 1 failed, 15299 passed |
| 2 | 3566 s (59.4 min) | 15300 passed |
| 3 | 2936 s (48.9 min) | 1 failed, 15299 passed |

- **Suite median S = 3467 s (about 58 min).**
- **Setup U = 0 s.** Importing the package from a warm checkout takes under a second.

## What this sets

- S > 8 min, so the batch cap is **B = 1** and red batches are **not bisected**. A single-PR
  batch that goes red is already the culprit.
- The Pro runner's `suite_timeout_s` is **5200** (about 1.5 × S).
- The dispatcher's `seed_suite_s` is **3467**, until the store has its own median.
- D-002 sets a 20-minute target. With S at about 58 min, every batch goes over it, so D-002
  alerts on every batch. It only alerts and blocks nothing. Meeting the target needs a
  faster or split suite.

## Known flaky tests

Runs 1 and 3 failed the same test:
`tests/test_reflection_ledger.py::TestIsolation::test_a_reflection_test_does_not_destroy_an_ambient_ledger_dir`.
A nested pytest process, running 3 small tests, hit its 120 s `subprocess` timeout while the
full suite loaded the machine. A red batch caused by this test alone is a flake: rerun it
before you blame the batch.

The full-suite run on the G1 oracle branch (2839 s) hit a second load-related timeout:
`tests/test_install_signals_window.py::test_signal_after_success_releases_lock[QUIT]`.
`install.sh` ran past the test's 30 s `subprocess` limit. Run on its own, the same test file
passed 3 out of 3 times. Treat it like the test above.

## Stability gate (suite speed-up step 7), 2026-12-21

Sequential two-pass runs at a54a878 on the Pro, W=4 (`-m 'not serial' -n 4 --dist loadfile`, then
`-m serial`). Counts matched in every run: C_full 15818 = C_ns 15686 + C_s 132.

| Run | Pass 1 wall | Pass 2 wall | Result |
|-----|-------------|-------------|--------|
| 1 | 525 s | 195 s | green |
| 2 | 533 s | 193 s | green |
| 3 | 525 s | 195 s | green |
| 4 | 565 s | 302 s | **red**: 1 failed in pass 2 |

- A green run takes about **12 min** (720-728 s), against S = 3467 s for the one-process suite.
- Run 4 failed `tests/test_install_signals_window.py::test_signal_after_success_releases_lock[HUP]`
  in the **serial** pass: `proc.wait(timeout=30)` timed out. Run alone it passed 5 of 5 (HUP and
  TERM), even at a 1-min load of 139. It is load-sensitive, not an xdist isolation bug, so a
  `serial` mark cannot fix it.
- Outcome: **state B** (stop rule 3). `suite_workers` stays 0, so the queue gate is unchanged. The
  follow-up is an owner-approved plan amendment for that test file, then the gate restarts at run 1.
- After five greens, step 7 from these walls would be suite_workers 4 and `suite_timeout_s` =
  max(ceil(1.5 x 867 / 60) x 60, ceil(7.5 x 302 / 60) x 60, 1800) = **2280**. Rollback:
  suite_workers 0, suite_timeout_s 5200.

## Stability gate restart 1 (plan amendment 1), 2026-12-21

After the load-safe fix to `tests/test_install_signals_window.py` (#227: the BASH_ENV hook sleeps
in 0.1 s steps, so a HUP lost in a forked child no longer stalls bash for 30 s), the gate restarted
at run 1 on main 677c878, W=4, same two passes. Counts matched in every run: C_full 15838 =
C_ns 15706 + C_s 132; 0 failed, 0 errors.

| Run | Pass 1 wall | Pass 2 wall | Total | Result |
|-----|-------------|-------------|-------|--------|
| 1 | 1038 s | 261 s | 1299 s | green (5-min load 47 at start) |
| 2 | 517 s | 187 s | 704 s | green |
| 3 | 515 s | 191 s | 706 s | green |
| 4 | 514 s | 187 s | 701 s | green |
| 5 | 630 s | 459 s | 1089 s | green (load rose to 183 during the run) |

- **ALL 5 GREEN**: phase 1 ends in state A. The serial test that failed run 4 of the first gate
  passed in all five runs, including under load 183.
- Step 7 values: suite_workers **4**; `suite_timeout_s` = max(ceil(1.5 x 1299 / 60) x 60,
  ceil(7.5 x 459 / 60) x 60, 1800) = max(1980, 3480, 1800) = **3480**. Rollback: suite_workers 0,
  suite_timeout_s 5200.
- A quiet green run takes about **12 min** (701-706 s) against S = 3467 s for the one-process
  suite: about 4.9x faster.
- Run 6 (the real runner path, batch b-20261221-ba0da6, PR #228, suite_workers 4): both passes
  in `suite.log`, counts match (pass 1: 15706, pass 2: 132), 1346 s at a 5-min load near 200
  against about 3460 s for the three serial batches before it. exit 1 with 3 failures, none from
  the workers: `test_fleet_skill_phase_a.py::...::test_the_ops_engine_is_actually_clean_under_that_scope`
  (`FileNotFoundError: 'ruff'`, the ssh forced command hands the runner sshd's bare PATH; the
  three serial batches before it failed the same way) and
  `test_hook_latency.py::test_tool_dispatch_median_is_under_the_ceiling[Bash|Edit]` (median
  5674/7908 ms against 4550/5700 under that load; it also failed serial batch b-20261221-b398d3).
- Set on the Pro: suite_workers 4, `suite_timeout_s` **3750**, not 3480: `ck queue oracle
  preflight` had a hard floor of 3750 then, sized for the old one-process suite (`FLOOR_S` in
  `oracle_preflight.py:13` is 2800 now). Preflight: `suite_timeout_s 3750 >= required 3750`.
- The dispatcher's `unreachable_cap_s` (default `heartbeat_s` + this 3750 = 4350 s) is how long it
  waits for a silent Pro, so a running suite can finish and be collected.
- 2026-12-21: `FLOOR_S` lowered to 2800 (about 1.5x the slowest loaded parallel batch, 1862 s).
  The preflight still demands 1.5x the median of recent batches when that is higher.

## Two-pass measuring run (suite speed-up step 1)

Run on the MacBook Pro, 2026-12-21, in a fresh worktree at fb09d45 (main, before the speed-up
code), with W = 4 workers (P = 6 performance cores, W = P - 2) and pytest-xdist 3.8.0. The Pro's
`suite_timeout_s` before this change: **5200** (the rollback value).

**Caveat: other jobs loaded the Pro heavily during this run and the audit (load average
400 to 620).** Every wall time below is inflated. Repeat step 1 on a quiet Pro before the
numbers are used to set `suite_timeout_s`.

| Collect | Count |
|---------|-------|
| `C_full` (`tests/`) | 15769 |
| `C_ns` (`-m "not serial"`) | 15638 |
| `C_s` (`-m serial`) | 131 |

`C_ns + C_s = C_full`.

| Pass | Command | Wall | Result |
|------|---------|------|--------|
| 1 | `-m "not serial" -n 4 --dist loadfile` | 1534 s (25.6 min) | 1 failed, 15553 passed, 81 skipped, 3 xfailed (= 15638) |
| 2 | `-m serial` | 335 s (5.6 min) | 1 failed, 129 passed, 1 skipped (= 131) |

Total: 1869 s (31.2 min), against the 3467 s G0 median, under heavier load than G0.

Failures, each re-run alone (stop rule 2):
- `tests/test_reflection_ledger.py::TestIsolation::test_a_reflection_test_does_not_destroy_an_ambient_ledger_dir`
  (pass 1): failed alone too on main (120 s `subprocess` timeout). With the speed-up change
  (`serial` mark, timeout 300 s) it passed alone in 296.6 s at load average 500, close to the new
  limit.
- `tests/test_hook_latency.py::test_tool_dispatch_median_is_under_the_ceiling[Bash]` (pass 2,
  already `serial`): median 4880 ms against the 4550 ms ceiling; passed alone (27.7 s). This is
  host load, not xdist.

Largest file by pass-1 time: `tests/test_install_overrides.py`, at least 444 s (its tests among the
60 slowest only), so at least 29% of the pass-1 wall. Whether it crosses the 40% line (614 s) is
undetermined; the quiet rerun of step 1 records `--durations=0` to get real per-file totals.

### Ten heaviest files (lower bounds: sum over the 60 slowest tests only, pass 1)

| Seconds | File |
|--------:|------|
| 444.4 | `tests/test_install_overrides.py` |
| 200.5 | `tests/test_install_receipts.py` |
| 162.2 | `tests/test_agent_memory_scaffold.py` |
| 155.9 | `tests/test_hook_delivery.py` |
| 120.1 | `tests/test_reflection_ledger.py` |
| 104.0 | `tests/test_install.py` |
| 102.5 | `tests/test_dispatch_payload.py` |
| 80.2 | `tests/test_install_settings_template.py` |
| 41.5 | `tests/test_doctor_json.py` |
| 29.7 | `tests/test_loop_detect_ce2.py` |

### The 60 slowest tests: pass 1 (under 4-way load) and alone

The "alone" run took 1299 s for the 60 tests in one process, also on a loaded Pro. Flagged
(load-sensitive) = pass 1 more than 2x alone and at least 5 s longer.

| Pass 1 s | Alone s | Flag | Test |
|---------:|--------:|------|------|
| 120.1 | 115.7 |  | `tests/test_reflection_ledger.py::TestIsolation::test_a_reflection_test_does_not_destroy_an_ambient_ledger_dir` |
| 99.9 | 65.6 |  | `tests/test_install_overrides.py::test_reinstall_over_modified_committed_tree_changes_no_tracked_file` |
| 82.6 | 32.1 | yes | `tests/test_dispatch_payload.py::TestLargePayloadIsNotRefused::test_a_two_megabyte_write_to_a_guarded_path_is_still_blocked` |
| 69.7 | 86.4 |  | `tests/test_install_overrides.py::test_hook_mode_is_set_on_the_first_run_so_the_second_is_a_no_op` |
| 65.9 | 33.1 |  | `tests/test_install_overrides.py::test_project_settings_keys_survive_reinstall_and_hooks_are_the_kits` |
| 63.0 | 88.2 |  | `tests/test_install_overrides.py::test_manifest_is_stable_across_reinstall_and_carries_foreign_keys` |
| 57.7 | 10.0 | yes | `tests/test_install.py::TestInstallSafety::test_reinstall_preserves_settings_local` |
| 39.9 | 40.9 |  | `tests/test_install_overrides.py::test_deleted_coordinator_command_stays_deleted` |
| 38.4 | 4.6 | yes | `tests/test_agent_memory_scaffold.py::TestMemorySurvivesReinstall::test_the_kit_owned_readme_is_still_installed` |
| 38.2 | 33.7 |  | `tests/test_install_receipts.py::UninstallActsOnlyOnReceiptOwnedFiles::test_the_write_flags_agree_when_only_a_partially_owned_file_changed` |
| 36.9 | 22.4 |  | `tests/test_install_receipts.py::TheInstallerKeepsWhatTheProjectOwns::test_a_project_security_allowlist_survives_a_reinstall` |
| 35.8 | 4.8 | yes | `tests/test_install_settings_template.py::test_template_never_hides_a_skill_a_full_install_protects` |
| 34.6 | 25.8 |  | `tests/test_install_overrides.py::test_unparseable_project_settings_aborts_without_touching_the_tree` |
| 34.0 | 14.2 | yes | `tests/test_agent_memory_scaffold.py::TestInstallerScaffold::test_the_agent_list_is_derived_not_hardcoded` |
| 32.2 | 6.6 | yes | `tests/test_hook_delivery.py::test_doctor_passes_wired_hook_check_on_clean_install` |
| 31.6 | 9.1 | yes | `tests/test_agent_memory_scaffold.py::TestMemorySurvivesReinstall::test_memory_survives_even_when_the_manifest_calls_it_kit_owned` |
| 30.2 | 10.5 | yes | `tests/test_agent_memory_scaffold.py::TestMemorySurvivesReinstall::test_a_reinstall_does_not_replace_real_memory_with_a_stub` |
| 29.7 | 10.0 | yes | `tests/test_loop_detect_ce2.py::test_adv_state_is_bounded` |
| 28.2 | 39.2 |  | `tests/test_install_overrides.py::test_parked_agent_in_agents_unused_is_not_reinstalled` |
| 28.0 | 13.1 | yes | `tests/test_agent_memory_scaffold.py::TestInstallerScaffold::test_reinstall_leaves_an_existing_memory_byte_identical` |
| 27.9 | 4.8 | yes | `tests/test_adapt_non_utf8_sources.py::test_end_to_end_config_json_has_no_replacement_character` |
| 27.1 | 8.9 | yes | `tests/test_install.py::TestInstallSafety::test_install_writes_manifest` |
| 27.0 | 17.6 |  | `tests/test_hook_delivery.py::test_log_and_unprovable_references_do_not_block_install` |
| 25.9 | 8.2 | yes | `tests/test_install_receipts.py::TheInstallerKeepsWhatTheProjectOwns::test_a_customized_constitution_survives_a_reinstall` |
| 25.9 | 18.2 |  | `tests/test_install_lock_stale.py::test_concurrent_takeover_of_dead_lock_has_one_winner` |
| 25.6 | 39.1 |  | `tests/test_install_overrides.py::test_manifest_removed_list_is_honoured_for_hooks` |
| 25.5 | 31.9 |  | `tests/test_install_receipts.py::TheInstallerKeepsWhatTheProjectOwns::test_a_custom_hook_survives_a_pre_manifest_update` |
| 25.3 | 8.7 | yes | `tests/test_eject.py::TestEject::test_an_unreadable_receipt_is_announced_not_swallowed` |
| 24.8 | 12.7 |  | `tests/test_loop_detect.py::test_state_bounded` |
| 24.2 | 6.2 | yes | `tests/test_doctor_bad_config_inputs.py::test_doctor_reports_a_failing_check_instead_of_a_traceback[hooks/config.json-[]]` |
| 23.1 | 3.0 | yes | `tests/test_eval_cli_flags.py::test_k_greater_than_trials_was_accepted_with_inconsistent_stats` |
| 22.9 | 10.1 | yes | `tests/test_install_settings_template.py::test_fresh_install_ships_the_three_keys` |
| 22.2 | 5.9 | yes | `tests/test_failure_classify_memory.py::test_stdin_tail_peak_memory_is_bounded` |
| 22.2 | 3.6 | yes | `tests/test_eval_prereg_flags.py::test_no_regression_without_prereg` |
| 22.0 | 5.1 | yes | `tests/test_hook_delivery.py::test_all_source_hook_assets_installed` |
| 21.9 | 31.2 |  | `tests/test_validator_restore_linear.py::test_validate_scales_linearly` |
| 21.9 | 4.3 | yes | `tests/test_doctor_json.py::test_breakage_carries_runnable_fix[<lambda>1]` |
| 21.6 | 7.8 | yes | `tests/test_install_receipts.py::TheInstallerKeepsWhatTheProjectOwns::test_a_dangling_symlink_is_not_a_preservation_failure` |
| 21.5 | 19.7 |  | `tests/test_install_settings_template.py::test_project_values_for_the_three_keys_win_on_reinstall` |
| 21.3 | 18.5 |  | `tests/test_hook_delivery.py::test_gitignored_hook_state_not_installed` |
| 20.9 | 84.7 |  | `tests/test_skill_roles.py::TestRealInstall::test_update_reapplies_roles_and_diff_stays_clean` |
| 20.6 | 18.7 |  | `tests/test_team_cli.py::test_status_shows_mine_and_open_within_15_lines` |
| 19.9 | 5.4 | yes | `tests/test_dispatch_payload.py::TestLargePayloadIsNotRefused::test_a_two_megabyte_write_payload_returns_zero` |
| 19.6 | 4.5 | yes | `tests/test_doctor_json.py::test_breakage_carries_runnable_fix[<lambda>0]` |
| 19.4 | 10.2 |  | `tests/test_doctor_fix_next_loop.py::test_fix_next_for_broken_config_json_actually_repairs_it` |
| 19.2 | 7.0 | yes | `tests/test_install.py::TestInstallSafety::test_mid_failure_preserves_existing_claude` |
| 19.2 | 116.9 |  | `tests/test_skill_apply.py::TestRealInstall::test_update_keeps_the_overrides_the_record_and_the_hook_profile` |
| 19.0 | 5.2 | yes | `tests/test_hook_delivery.py::test_every_wired_hook_resolves_after_install` |
| 19.0 | 13.6 |  | `tests/test_install_receipts.py::UninstallActsOnlyOnReceiptOwnedFiles::test_uninstall_is_not_blocked_by_a_modified_partially_owned_file` |
| 18.3 | 6.5 | yes | `tests/test_doctor_parked_agents.py::test_parked_agents_count_toward_the_expected_set` |
| 17.6 | 9.1 |  | `tests/test_install_receipts.py::TheInstallerKeepsWhatTheProjectOwns::test_a_customized_constitution_survives_an_uninstall` |
| 17.6 | 12.8 |  | `tests/test_install_overrides.py::test_fresh_install_still_copies_settings` |
| 17.6 | 10.2 |  | `tests/test_hook_delivery.py::test_no_runtime_state_installed` |
| 17.3 | 10.3 |  | `tests/test_kit_update_e2e.py::test_runtime_state_is_never_managed` |
| 17.2 | 4.5 | yes | `tests/test_doctor_gate.py::TestUnconfiguredCommandsStayEmpty::test_a_failed_rewrite_blanks_the_commands_rather_than_leaking` |
| 16.9 | 8.9 |  | `tests/test_hook_delivery.py::test_python_hooks_installed_and_executable` |
| 16.9 | 3.4 | yes | `tests/queue_flow/test_block_dispatch.py::test_bash_only_matcher_misses_write` |
| 16.8 | 20.2 |  | `tests/test_startup_smoke.py::test_smoke_timeout_without_timeout_binary` |
| 16.8 | 3.5 | yes | `tests/test_eval_cli_forwarding.py::test_dry_run_trials_json_end_to_end` |
| 15.8 | 11.8 |  | `tests/test_install_receipts.py::TheRegistryDescribesWhatWasInstalled::test_doctor_strict_is_clean_on_a_fresh_install` |

Load-sensitivity report (stop rule 3): 30 of the 60 are flagged, all outside
`tests/test_reflection_ledger.py`. Most are `install.sh` end-to-end tests. They all passed in
pass 1; they are a finding for the owner, not edited by this change. `suite_workers` stays 0
until the stability gate passes.
