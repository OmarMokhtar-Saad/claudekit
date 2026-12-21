#!/bin/bash
. /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E/env4.sh
cd /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E/r4
for f in test_command_guard_crash test_install_signals test_conftest_src_path test_decisions test_session_start_hygiene test_reflection_ledger test_project_map_bidi test_session_model_argv test_concurrency_guard test_delivery_contract_smoke test_protected_differential_gate test_entropy_stopwords; do
  echo "### $f"
  CK_RAW_OUTPUT=1 timeout 900 python3 -m pytest tests/$f.py -p no:cacheprovider -q 2>&1 | grep -E "^rootdir|passed|failed|no tests ran|^FAILED|error" | cut -c1-200 | head -6
done
git status --short | head; git tag | head -3
