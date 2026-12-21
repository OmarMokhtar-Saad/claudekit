#!/bin/bash
. /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/C/r3/env3.sh
cd $R/fresh
F="$(cat ../files.txt) tests/test_handoff_receipt.py tests/test_fleet_sync_atomic.py tests/test_fleet_sync_autocompact.py tests/test_fleet_sync_errors.py tests/test_instruction_conflicts.py"
perl -e 'alarm 500; exec @ARGV' $PY -m pytest $F -p no:cacheprovider > $R/baseline.txt 2>&1
