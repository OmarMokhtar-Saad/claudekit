#!/usr/bin/env bash
# usage: mut.sh <label> <file-rel-to-src> <python-sub-from> <python-sub-to> <tests...>
# applies literal substitution (must match), runs tests, restores via git checkout. prints proof.
. /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/B/tools/env.sh
label=$1; f=$2; a=$3; b=$4; shift 4
cd $R/src
/usr/bin/python3 - "$f" "$a" "$b" <<'PY' || { echo "MUTATION DID NOT APPLY ($label)"; exit 9; }
import sys
f,a,b=sys.argv[1:4]
s=open(f).read()
n=s.count(a)
if n<1: sys.exit(1)
open(f,'w').write(s.replace(a,b,1))
PY
echo "[$label] diff: $(git diff --stat | tail -1)"
echo "[$label] claudekit.__file__=$(/usr/bin/python3 -c 'import claudekit;print(claudekit.__file__)')"
/usr/bin/python3 -m pytest "$@" -p no:cacheprovider -x 2>&1 | grep -E "^rootdir|passed|failed|FAILED|error" | cut -c1-200 | tail -6
git checkout -q -- "$f"; echo "[$label] restored: $(git status --porcelain | wc -l) dirty"
