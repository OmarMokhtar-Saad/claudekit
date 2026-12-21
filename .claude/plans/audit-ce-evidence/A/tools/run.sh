#!/bin/bash
# usage: run.sh <test files...>   (isolated: PYTHONPATH pinned to the copy)
R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/A
cd $R/src
export PYTHONPATH=$R/src/src HOME=$R/home
echo "IMPORT: $(/usr/local/bin/python3 -c 'import claudekit;print(claudekit.__file__)')"
PYTHONDONTWRITEBYTECODE=1 /usr/local/bin/python3 -m pytest "$@" -p no:cacheprovider 2>&1 | grep -E "^rootdir|passed|failed|^FAILED|no tests ran|^ERROR" | cut -c1-200
