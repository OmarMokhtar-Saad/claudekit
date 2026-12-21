#!/bin/bash
# usage: mut.sh <name> <file> <python-regex-from> <replacement> <test files...>
R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/D
name=$1; f=$2; from=$3; to=$4; shift 4
cd $R/fresh
python3 - "$f" "$from" "$to" <<'PY'
import sys,re
f,a,b=sys.argv[1:4]
s=open(f).read()
n=s.count(a)
assert n==1,("match count",n)
open(f,"w").write(s.replace(a,b))
PY
rc=$?
if [ $rc -ne 0 ]; then echo "$name: MUTATION NOT APPLIED"; git checkout -- "$f"; exit 3; fi
git diff --stat | tail -1
$R/pt.sh "$@" > $R/mut-$name.log 2>&1
echo "$name rc=$?"
grep -m1 rootdir $R/mut-$name.log
grep -E "^(FAILED|ERROR)" $R/mut-$name.log | cut -c1-180 | head -5
tail -1 $R/mut-$name.log | cut -c1-200
git checkout -- "$f"; find $R/fresh -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null
git status --short | head -3
