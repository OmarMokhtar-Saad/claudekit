#!/usr/bin/env bash
# baseline run of all Area B test groups, in parallel, logs under logs/
cd /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/B/src
run() { n=$1; shift; CK_RAW_OUTPUT=1 PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 -m pytest "$@" -p no:cacheprovider > ../logs/base-$n.log 2>&1 & }
run git tests/test_git_state_*.py
run val1 tests/test_validator_segmentation.py tests/test_validator_split.py tests/test_validator_loaders.py tests/test_validator_heredoc.py tests/test_validator_ce_heredoc.py tests/test_validator_ce_heredoc_mutation.py
run val2 tests/test_validator_differential_baseline.py tests/test_validator_differential_widenings.py tests/test_validator_differential.py tests/test_validator_vs_bash.py tests/test_validator_vs_bash_cli.py tests/test_validator_vs_bash_containment.py
run misc tests/test_security.py tests/test_security_hooks.py tests/test_security_hardening.py tests/test_hook_count.py tests/test_hook_inventory.py tests/test_hook_delivery.py tests/test_hook_behavioral_coverage.py tests/test_hooks_ce_live_tasks.py tests/test_concurrency_guard.py
wait
