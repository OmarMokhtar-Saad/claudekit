#!/usr/bin/env bash
# usage: runpy.sh <test files...>   (from src; prints rootdir + summary)
cd /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/B/src
CK_RAW_OUTPUT=1 PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 -m pytest "$@" -p no:cacheprovider 2>&1 | grep -E "^rootdir|passed|failed|error|FAILED|ERROR|xfailed" | tail -${TAILN:-12}
