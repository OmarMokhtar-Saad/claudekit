#!/bin/bash
# usage: mut.sh <label> <file rel to src> <sed expr> <testfile...>
R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/C
S=$R/src; label=$1; f=$2; expr=$3; shift 3
cd $S; export PYTHONPATH=$S/src; export PATH=$S/.claude/hooks:$PATH; imp=$(/usr/local/bin/python3 -c "import claudekit;print(claudekit.__file__)")
git diff --quiet || { echo "DIRTY TREE before $label"; exit 9; }
sed -i '' "$expr" "$f"
if git diff --quiet; then echo "$label | NO-OP mutation (sed matched nothing)"; exit 8; fi
out=$(PYTHONDONTWRITEBYTECODE=1 perl -e "alarm 150; exec @ARGV" /usr/local/bin/python3 -m pytest "$@" -p no:cacheprovider 2>&1)
git checkout -q -- "$f"; find . -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null
root=$(echo "$out" | grep -m1 '^rootdir' )
sum=$(echo "$out" | tail -1 | tr -d "=")
died=$(echo "$out" | grep -E '^FAILED' | sed 's/ - .*//' | head -3 | tr '\n' ';')
echo "$label ; import=$imp ; $f | $expr | $root | $sum | died: ${died:-NONE}"
