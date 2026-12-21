#!/bin/bash
# usage: mut5.sh <label> <file rel> <sed expr> <testfile...>  ; like r3/mut3.sh but xdist -n 6 --dist loadfile, alarm 1700, full log in r5/logs
R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/C/r3
. $R/env3.sh
S=$R/fresh; label=$1; f=$2; expr=$3; shift 3
cd $S
imp=$($PY -c "import claudekit;print(claudekit.__file__)")
git diff --quiet || { echo "DIRTY TREE before $label"; exit 9; }
sed -i '' "$expr" "$f"
if git diff --quiet; then echo "$label | NO-OP mutation"; exit 8; fi
out=$(perl -e 'alarm 1700; exec @ARGV' $PY -m pytest "$@" -p no:cacheprovider -n 6 --dist loadfile 2>&1)
git checkout -q -- "$f"; find . -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null
echo "$out" > $R/../r5/logs/$label.log
dirty=$(git status --short | wc -l | tr -d ' ')
root=$(echo "$out" | grep -m1 '^rootdir' | sed "s#$R/##")
sum=$(echo "$out" | tail -1 | tr -d "=")
died=$(echo "$out" | grep -E '^FAILED' | sed 's/ - .*//' | head -4 | tr '\n' ';')
echo "$label | nfiles=$# | import=${imp#$R/} | ${root:-rootdir-not-printed} | $sum | died: ${died:-NONE} | tree_dirty_after=$dirty"
