#!/bin/bash
# usage: mut3.sh <label> <file rel> <sed expr> <testfile...>   (works only in r3/fresh)
R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/C/r3
. $R/env3.sh
S=$R/fresh; label=$1; f=$2; expr=$3; shift 3
cd $S
imp=$($PY -c "import claudekit;print(claudekit.__file__)")
git diff --quiet || { echo "DIRTY TREE before $label"; exit 9; }
sed -i '' "$expr" "$f"
if git diff --quiet; then echo "$label | NO-OP mutation"; exit 8; fi
out=$(perl -e 'alarm 200; exec @ARGV' $PY -m pytest "$@" -p no:cacheprovider 2>&1)
git checkout -q -- "$f"; find . -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null
root=$(echo "$out" | grep -m1 '^rootdir' | sed "s#$R/##")
sum=$(echo "$out" | tail -1 | tr -d "=")
died=$(echo "$out" | grep -E '^FAILED' | sed 's/ - .*//' | head -3 | tr '\n' ';')
echo "$label | import=${imp#$R/} | $root | $sum | died: ${died:-NONE}"
