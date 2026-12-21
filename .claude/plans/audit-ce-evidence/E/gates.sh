#!/bin/bash
. /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E/env.sh
cd /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E/src
for s in gen-docs gen-registry gen-model-policy check-context-floor check-rule-owners gen-plan-index gen-kit-history build-changelog gen-agents-mirror; do
  echo "### $s"; CK_RAW_OUTPUT=1 timeout 120 python3 scripts/$s.py --check 2>&1 | tail -4 | cut -c1-250; echo "rc=${PIPESTATUS[0]}"
done
