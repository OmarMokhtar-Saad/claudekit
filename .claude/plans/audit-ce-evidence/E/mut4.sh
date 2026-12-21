#!/bin/bash
# usage: mut.sh <label> <file> <old> <new> <nth|0> -- <pytest files...>
. /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E/env4.sh
R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E
cd $R/r4; [ -n "$UNSET_PP" ] && unset PYTHONPATH
label=$1; file=$2; old=$3; new=$4; nth=$5; shift 6
echo "### $label"
python3 -I $R/mut.py "$file" "$old" "$new" $nth || exit 9
git diff --stat | tail -1
find . -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null
CK_RAW_OUTPUT=1 timeout 900 python3 -m pytest "$@" -p no:cacheprovider -rf 2>&1 | grep -E "^rootdir|passed|failed|no tests ran|^FAILED" | cut -c1-170 | head -${TAILN:-6}
git checkout -q -- "$file"; git status --short | head -2
