"""Vetted constants for docs readers mode: which files count as docs, which tests read them.

Config can only switch the mode on (``docs_only_readers``); it cannot add globs or readers.
tests/queue_flow/test_docs_readers_guard.py scans tests/ and fails when a test file that reads
these paths is missing from READER_TESTS, so a new reader cannot silently escape the fast path.
Entries are test files, or pytest node ids (file::test) when only some tests of a big file read docs.
"""
from __future__ import annotations

from typing import Tuple

VETTED_GLOBS: Tuple[str, ...] = (".claude/plans/**", "docs/**")

READER_TESTS: Tuple[str, ...] = (
    "tests/queue_flow/test_launchd_templates.py",
    "tests/queue_flow/test_suite_marker_partition.py",
    "tests/test_008_b3c1_simplifier_merge.py",
    "tests/test_008_b3c2_silent_failure_merge.py",
    "tests/test_008_b3c3_language_checklists.py",
    "tests/test_008_b3c7_harness_fold.py",
    "tests/test_008_batch2_merges.py",
    "tests/test_delegation_layer.py",
    "tests/test_domain_skills_contract.py",
    "tests/test_fileguard_allowlist.py::test_docs_state_file_guard_gate_is_strict_only_advisory",
    "tests/test_fileguard_allowlist.py::test_hooks_doc_states_not_a_sandbox_and_bash_not_covered",
    "tests/test_gen_agent_hooks.py",
    "tests/test_heldout_set.py",
    "tests/test_hook_count.py",
    "tests/test_hook_delivery.py",
    "tests/test_install.py",
    "tests/test_install_hook_count.py",
    "tests/test_install_receipts.py",
    "tests/test_kit_history.py",
    "tests/test_model_policy.py",
    "tests/test_packaging.py",
    "tests/test_plan_index.py",
    "tests/test_plan_index_not_tracked.py",
    "tests/test_registry_drift.py",
    "tests/test_request_shaping.py",
    "tests/test_stale_docs.py",
    "tests/test_structure.py",
    "tests/test_worktree_docs.py",
)
