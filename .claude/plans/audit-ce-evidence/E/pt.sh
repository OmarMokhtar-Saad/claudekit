#!/bin/bash
# usage: pt.sh <pytest args>; prints rootdir + summary lines only
. /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E/env.sh
cd /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E/src
CK_RAW_OUTPUT=1 timeout 1200 python3 -m pytest "$@" -p no:cacheprovider 2>&1 | grep -E "^rootdir|passed|failed|error|FAILED|ERROR|no tests ran" | tail -${TAILN:-15}
