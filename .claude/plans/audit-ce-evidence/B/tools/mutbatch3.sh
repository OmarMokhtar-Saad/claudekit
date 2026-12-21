#!/usr/bin/env bash
# Round 3 mutation batch. Output -> logs/mutbatch3.log (run by caller). No set -e.
M=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/B/tools/mut.sh
GC=src/claudekit/security/git_checks.py; CV=src/claudekit/security/command_validator.py
RR=.claude/hooks/retry-receipt-gate.py; EN=src/claudekit/security/entropy.py
GV=.claude/hooks/git_state_victims.py
$M C01-CANARY-retry-never-blocks $RR 'return 2, ADVICE' 'return 0, ADVICE' tests/test_retry_receipt_gate.py
$M M02-gated-agent-only $RR 'GATED = {"Agent", "Task"}' 'GATED = {"Agent"}' tests/test_retry_receipt_gate.py
$M M04b-nonprompt-fail-open $RR 'return 2, "retry-receipt-gate: Agent/Task payload' 'return 0, "retry-receipt-gate: Agent/Task payload' tests/test_retry_receipt_gate.py
$M M04c-unreadable-fail-open $RR 'return 2, "retry-receipt-gate: unreadable' 'return 0, "retry-receipt-gate: unreadable' tests/test_retry_receipt_gate.py
$M M05-proven-red-hook-passes $RR 'return 2, ADVICE' 'return 0, ADVICE' tests/test_gate_proven_red.py
$M M06-exit2-regex-blind tests/gate_red_proof.py 'EXIT_2 = re.compile(r"\bexit 2\b' 'EXIT_2 = re.compile(r"\bNEVERMATCH2\b' tests/test_gate_proven_red.py
$M M07-restore-guard-off $CV 'if _git_restore_violation(command):' 'if False and _git_restore_violation(command):' tests/test_validator_restore_linear.py
$M M07b-restore-guard-off-wide $CV 'if _git_restore_violation(command):' 'if False and _git_restore_violation(command):' tests/test_security.py tests/test_validator_segmentation.py tests/test_concurrency_guard.py
$M M08-restore-staged-always-ok $GC 'return "--staged" not in args or' 'return False and "--staged" not in args or' tests/test_validator_restore_linear.py
$M M09-cred-guard-off $CV 'reason = credential_url_violation(command)' 'reason = None' tests/test_validator_remote_credentials.py
$M M10-cred-no-clone $GC 'push|pull|fetch|clone|' 'push|pull|fetch|' tests/test_validator_remote_credentials.py
$M M11-cred-no-token-prefix $GC 'gh[oprsu]_|github_pat_|' 'github_pat_|' tests/test_validator_remote_credentials.py
$M M12-cred-userpass-off $GC '_CRED_USER_PASS.search(piece) or ' 'False and _CRED_USER_PASS.search(piece) or ' tests/test_validator_remote_credentials.py
$M M13-reset-hard-row src/claudekit/security/command_rules.py "r'[^;&|]*--hard\b'" "r'[^;&|]*--hardx\b'" tests/test_validator_linear_patterns.py
$M M14-entropy-threshold $EN 'MIN_ENTROPY_BITS = 3.5' 'MIN_ENTROPY_BITS = 9.9' tests/test_entropy_cli.py tests/test_entropy_advisory.py tests/test_entropy_precommit.py tests/test_entropy_stopwords.py
$M M14b-entropy-threshold-zero $EN 'MIN_ENTROPY_BITS = 3.5' 'MIN_ENTROPY_BITS = 0.0' tests/test_entropy_cli.py tests/test_entropy_advisory.py tests/test_entropy_precommit.py tests/test_entropy_stopwords.py
$M M15-entropy-allow-marker $EN 'or ALLOW_MARKER in line' '' tests/test_entropy_cli.py tests/test_entropy_advisory.py tests/test_entropy_precommit.py
$M M16-branch-D-off $GV 'if "D" in shorts or' 'if False and "D" in shorts or' tests/test_git_state_branch.py
$M M17-branch-remote-skip $GV 'if "-r" in args or "--remotes" in longs or "r" in shorts:' 'if False:' tests/test_git_state_branch.py tests/test_git_state_residuals.py tests/test_git_state_refs.py
$M M18-stash-foreign-off .claude/hooks/git_state.py 'return current is None or stash_owner(cwd, ref) != current' 'return False' tests/test_git_state_stash.py
echo BATCH-DONE
