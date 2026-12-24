"""Audited exemptions for the docs readers guard: touch docs/ or .claude/plans but never read them.

Each group was checked two ways: a runtime open/scandir/Popen hook over the whole of tests/
recorded no read of the repo's docs/ or .claude/plans in any of these files, and a read of the
matches showed the reason below. Moving a file out of here means adding it to READER_TESTS.
"""
from __future__ import annotations

from typing import Dict

_REASONS = {
    "helper module: shared test setup, reads nothing itself": (
        "tests/_dispatch_sandbox.py", "tests/_entropy_hook_helpers.py",
        "tests/_project_map_helpers.py", "tests/_review_risk_helpers.py",
        "tests/src_no_test_helpers.py"),
    "builds a tmp tree (tmp_path / temp dirs / fake repos) and reads that, not the real repo": (
        "tests/queue_flow/test_eligibility.py", "tests/queue_flow/test_forge_gh.py",
        "tests/queue_flow/test_mirror_pull.py", "tests/queue_flow/test_runner_checks_wiring.py",
        "tests/test_adapt.py", "tests/test_decisions.py",
        "tests/test_dispatch_sandbox.py", "tests/test_eject.py", "tests/test_entropy_cli.py",
        "tests/test_entropy_limits.py", "tests/test_entropy_precommit.py",
        "tests/test_gate_scope.py", "tests/test_handoff_receipt.py", "tests/test_hook_paths.py",
        "tests/test_preserve_assets.py", "tests/test_project_graph.py", "tests/test_project_map.py",
        "tests/test_project_map_binary.py", "tests/test_project_map_budget.py",
        "tests/test_project_map_excludes.py", "tests/test_rejection_briefs.py",
        "tests/test_review_panel_script.py", "tests/test_review_rates.py",
        "tests/test_review_record_plan.py", "tests/test_review_risk.py",
        "tests/test_review_risk_keywords.py", "tests/test_review_risk_names.py",
        "tests/test_review_risk_state.py", "tests/test_rule_owners.py"),
    "feeds a hook or CLI a payload that merely names a docs or plans path": (
        "tests/test_agent_tool_grant_drift.py", "tests/test_brief_contract_gate.py",
        "tests/test_checkpoint_gate_identity.py", "tests/test_checkpoint_gate_race.py",
        "tests/test_cli_flow.py", "tests/test_cli_live_findings.py",
        "tests/test_command_bash_parse.py", "tests/test_compaction_cadence.py",
        "tests/test_concurrency_guard.py", "tests/test_context_budget_gate.py",
        "tests/test_critic_read_scope.py", "tests/test_day_one_blockers.py",
        "tests/test_delivery_contract_smoke.py", "tests/test_dod_stop_gate.py",
        "tests/test_dod_stop_gate_ce2.py", "tests/test_dod_stop_gate_edits.py",
        "tests/test_fleet_skill_phase_a.py", "tests/test_hook_live_findings.py",
        "tests/test_implement_subagent.py", "tests/test_panel_guard.py",
        "tests/test_path_guard_hardening.py", "tests/test_pipeline_e2e.py",
        "tests/test_plan_gate_hooks.py", "tests/test_pre_plan_hook.py",
        "tests/test_read_window_guard.py", "tests/test_security_reminder_coverage.py",
        "tests/test_src_no_test.py", "tests/test_src_no_test_hook.py",
        "tests/test_src_no_test_mutants.py", "tests/test_src_no_test_range.py",
        "tests/test_test_protect_gate.py", "tests/test_web_park.py"),
    "string constants only: the words docs or plans inside asserted prose or source snippets": (
        "tests/test_008_b3c4_docs_merge.py", "tests/test_audit_followups_1220.py",
        "tests/test_behavior_spec.py", "tests/test_silent_failure_lint.py",
        "tests/test_single_source_contracts.py", "tests/test_validator_segmentation.py",
        "tests/queue_flow/test_block_quarantine_write.py"),
    "names a script that touches docs or plans but runs it on a tmp tree, imports only its counters, or only asserts its name": (
        "tests/_worktree_fixtures.py", "tests/gate_red_cases.py", "tests/test_agent_memory_scaffold.py",
        "tests/test_agent_prompt_size.py", "tests/test_approval_machinery.py",
        "tests/test_ci_job_layout.py", "tests/test_dispatch_payload.py",
        "tests/test_dod_gate_split.py", "tests/test_eval_replay.py", "tests/test_evals.py",
        "tests/test_hooks_behavioral.py", "tests/test_output_filter.py",
        "tests/test_protected_differential_gate.py", "tests/test_review_panel.py",
        "tests/test_reviewer_block_in_report.py", "tests/test_session_digest.py",
        "tests/test_skill_new.py", "tests/test_spawn_doc.py", "tests/test_worktree_archive.py",
        "tests/test_worktree_concurrency.py", "tests/test_worktree_containment.py",
        "tests/test_worktree_manager.py", "tests/test_worktree_reap.py"),
    "runs the installer, doctor or a CLI against a tmp project; the installer names plans/archive only to skip runtime-state files, and the tree it reads is the tmp copy": (
        "tests/test_cli.py", "tests/test_cli_fleet.py", "tests/test_command_guard_crash.py",
        "tests/test_doctor_gate.py", "tests/test_doctor_json.py",
        "tests/test_doctor_parked_agents.py", "tests/test_eval_cassettes_fresh.py",
        "tests/test_fleet_sync_atomic.py", "tests/test_fleet_sync_autocompact.py",
        "tests/test_git_checks_header.py", "tests/test_install_backup_retention.py",
        "tests/test_install_git_locks.py", "tests/test_install_gitignore_state.py",
        "tests/test_install_lock.py", "tests/test_install_lock_stale.py",
        "tests/test_install_lock_sweep.py", "tests/test_install_overrides.py",
        "tests/test_install_settings_template.py", "tests/test_install_signals.py",
        "tests/test_install_signals_window.py", "tests/test_kit_update_e2e.py",
        "tests/test_new_commands.py", "tests/test_new_skills.py",
        "tests/test_review_risk_plan_files.py", "tests/test_shell_lint.py",
        "tests/test_skill_apply.py", "tests/test_skill_references.py",
        "tests/test_skill_roles.py", "tests/test_skills_profile_preserved.py",
        "tests/test_test_depth_by_tier.py", "tests/test_validator_heredoc_ask.py",
        "tests/test_validator_split.py", "tests/test_version_precedence.py",
        "tests/validator_tree_helpers.py"),
    "copies the kit (incl. .claude/plans, docs/) to a tmp dir and installs from it; install.sh never reads plans or docs content, proven by a run with plans/archive deleted+moved, docs edited and new files added in both trees (77 passed)": (
        "tests/test_hook_delivery.py", "tests/test_install.py",
        "tests/test_install_hook_count.py", "tests/test_install_receipts.py"),
    "runs ci_checks_guards only on make_root tmp trees; the real-repo guard run lives in tests/test_ci_guard_bodies.py": (
        "tests/ci_checks/test_guards.py",),
    "receipt scope-none checks: docs/ paths are files made in a GitFix tmp git tree": (
        "tests/queue_flow/test_receipt_check_cli.py", "tests/queue_flow/test_receipt_scope_none.py"),
}

EXEMPT: Dict[str, str] = {path: why for why, paths in _REASONS.items() for path in paths}
