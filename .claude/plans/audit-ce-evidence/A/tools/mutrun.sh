#!/bin/bash
# usage: mutrun.sh <id> <file relative to fresh> <old> <new> <test files...>
# Applies one mutant in <root>/fresh, runs the tests (rootdir must be <root>/fresh), restores, prints one line.
R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/A
ID=$1; F=$2; OLD=$3; NEW=$4; shift 4
cd $R/fresh || exit 1
export PYTHONPATH=$R/fresh/src HOME=$R/home PYTHONDONTWRITEBYTECODE=1
/usr/local/bin/python3 $R/tools/mut.py "$F" "$OLD" "$NEW" >/dev/null || { echo "$ID: MUTATION NOT APPLIED"; exit 1; }
OUT=$(/usr/local/bin/python3 -m pytest "$@" -p no:cacheprovider -x --tb=no 2>&1)
git -C $R/fresh checkout -q -- "$F"; find $R/fresh -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null
ROOTDIR=$(echo "$OUT" | grep -m1 '^rootdir')
SUM=$(echo "$OUT" | grep -E ' passed| failed|no tests ran|error' | tail -1)
FIRST=$(echo "$OUT" | grep -m1 '^FAILED' | cut -c1-150)
echo "$ID | $ROOTDIR | $SUM | $FIRST | git-status: $(git -C $R/fresh status --short | wc -l)"
